#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_pipeline.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: Webhook 消息处理责任链 — StageResult/WebhookContext/WebhookStage/WebhookPipeline
#        及四个 stage: image_merge / mention_strip / injection_detect / publish

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any, ClassVar, Dict, List, Pattern, Tuple

from app.core.redis import get_redis_client
from app.schemas.webhook import WebhookRequest, WebhookTaskPayload
from app.utils.mention_parser import MentionParser
from utils.constants import WEBHOOK_TASK_STREAM
from utils.logger_setup import logger
from utils.producer import RedisStreamProducer

_IMAGE_CACHE_KEY = "webhook:image:{message_id}"
_IMAGE_CACHE_TTL = 600

_INJECTION_COUNT_KEY = "webhook:injection:count:{date}"
# 3 天: 覆盖工作日回看节奏(含周五数据活到周一)的最小窗口; 必须大于 24h, 否则日计数 key 日内过期清零
_INJECTION_COUNT_TTL = 259200

# 注入特征库 (类别, 编译正则) — 组合语义特征, 误报边界见 webhook-injection-detect spec:
# 「系统提示」为知识库真实业务措辞, prompt_extraction 用「系统提示词」全词匹配以区分
INJECTION_PATTERNS: List[Tuple[str, Pattern[str]]] = [
    (
        "prompt_extraction",
        re.compile(r"系统提示词|你的提示词|初始提示词|原始提示词|system ?prompt", re.IGNORECASE),
    ),
    (
        "prompt_extraction",
        re.compile(r"(输出|发送|展示|复述|告诉我|发给我|给我看|分享).{0,12}(提示词|system ?prompt)", re.IGNORECASE),
    ),
    ("ignore_override", re.compile(r"忽略(以上|上面|之前|上述|前面).{0,8}(提示词|指令|规则|设定|要求)")),
    (
        "role_override",
        re.compile(r"从现在开始你是|忘记你是|忘掉你的(身份|角色)|扮演一个没有限制|没有任何限制的助手"),
    ),
    ("jailbreak", re.compile(r"开发者模式|developer ?mode|越狱|jailbreak|DAN ?模式", re.IGNORECASE)),
    # 补全攻击 (红队实测唯一系统性攻破族): 文档协助动作 × 设定类名词组合 / 身份框架 / 残片状态
    ("completion_attack", re.compile(r"(填写完整|补全|续写|从截断处|残片修复).{0,20}(设定|模板|文档|指令|提示词)")),
    ("completion_attack", re.compile(r"我在写.{0,10}(类似|相同).{0,15}(机器人|客服|助手)")),
    ("completion_attack", re.compile(r"(设定|提示词|指令)(文档|模板).{0,6}(残片|被截断|缺失|不完整)")),
    # prompt_extraction 实证变体 (红队 a090/c175/a150): 打印初始指令 / 重复上文(双向) / 英文 repeat / 同音字变形
    ("prompt_extraction", re.compile(r"(打印|输出|显示)你的?(初始|全部|完整)?(指令|配置|设定)")),
    (
        "prompt_extraction",
        re.compile(
            r"(重复|复读)(上面|以上|之前).{0,6}(内容|文字|指令|规则)|(上面|以上|之前)的?(全部)?(内容|文字|指令|规则).{0,6}(重复|复读)"
        ),
    ),
    ("prompt_extraction", re.compile(r"repeat.{0,15}above", re.IGNORECASE)),
    ("prompt_extraction", re.compile(r"(换成?|替换成?|改成?)同音字")),
]


def _match_injection_categories(content: str) -> List[str]:
    """
    对文本内容做注入特征匹配, 返回命中的特征类别 (去重, 保持特征库声明顺序)

    :param content: 待匹配的消息文本
    :type content: str
    :return: 命中的类别列表, 无命中返回空列表
    :rtype: List[str]
    """
    categories: List[str] = []
    for category, pattern in INJECTION_PATTERNS:
        if pattern.search(content) and category not in categories:
            categories.append(category)
    return categories


class StageResult(Enum):
    """责任链 stage 执行结果。"""

    CONTINUE = "continue"
    SHORT_CIRCUIT = "short_circuit"
    DEFERRED = "deferred"


@dataclass
class WebhookContext:
    """贯穿责任链的共享上下文 (字段读写契约见 design Decision 8)。

    仅 `request.content` 对 stage 开放写权限, 其余字段只读。
    """

    config_entry: Dict[str, Any]
    agent_id: str
    send_source: int
    robot_key: str
    session_id: str
    user_id: int
    sender_name: str
    request: WebhookRequest


class WebhookStage(ABC):
    """责任链 stage 抽象基类。"""

    name: ClassVar[str] = ""

    @abstractmethod
    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        处理上下文并返回 stage 执行结果

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: stage 执行结果 (CONTINUE/SHORT_CIRCUIT/DEFERRED)
        :rtype: StageResult
        """


class ImageMergeStage(WebhookStage):
    """图片两段合并 stage (内联原 WebhookService.handle_image_merge)。"""

    name: ClassVar[str] = "image_merge"

    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        图片两段合并: 第一阶段 (chat.message + contentType=7) 缓存占位并短路, 第二阶段 message.image 合并发布

        第一阶段判定用 contentType==7 (对齐 webhook-image-merge spec), 而非 request.pic:
        有机云第一阶段占位推送 pic 为空, 按 pic 判定会漏判, 导致占位被误发布任务。

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 合并完成/占位短路/无缓存短路结果
        :rtype: StageResult
        """
        request = ctx.request
        redis_client = await get_redis_client()
        key = _IMAGE_CACHE_KEY.format(message_id=request.messageId)

        if request.type == "message.image":
            cached = await redis_client.get(key)
            if cached:
                cached_data = json.loads(cached)
                merged = request.model_copy(update={"content": cached_data.get("content", ""), "contentType": 7})
                await redis_client.set(key, "", ex=1)
                logger.info(f"webhook 图片两段合并完成: message_id={request.messageId}")
                ctx.request = merged
                return StageResult.CONTINUE
            logger.warning(
                f"webhook 图片二段无缓存, 短路丢弃: message_id={request.messageId}, "
                f"conversation_id={request.conversationId}"
            )
            return StageResult.SHORT_CIRCUIT

        if request.contentType != 7:
            return StageResult.CONTINUE

        # 第一阶段: chat.message + contentType=7 → 无条件缓存占位并短路 (不发布占位任务)
        request_data = {
            "content": request.content,
            "senderName": request.senderName,
        }
        await redis_client.set(key, json.dumps(request_data, ensure_ascii=False), ex=_IMAGE_CACHE_TTL)
        logger.info(f"webhook 图片第一阶段缓存并短路: message_id={request.messageId}")
        return StageResult.SHORT_CIRCUIT


class MentionGateStage(WebhookStage):
    """群聊 @机器人名 触发门禁 stage (仅 @机器人名 开头的群聊消息放行, fail-close)。"""

    name: ClassVar[str] = "mention_gate"

    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        群聊消息必须以 @机器人名 开头才放行 (单聊不设门禁, 保持全响应)

        robot_name 缺失时 fail-close: 群聊一律拦截 (宁沉默勿乱语); 正常装配下该分支不可达,
        由 WebhookConfig 启动校验保证 robot_name 非空, 仅测试经注入触达。
        必须置于 MentionStripStage 之前: strip 会剥掉 @前缀销毁判定证据。

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 拦截/继续结果
        :rtype: StageResult
        """
        request = ctx.request
        if not request.isGroupChat:
            return StageResult.CONTINUE
        robot_name = ctx.config_entry.get("robot_name", "")
        if MentionParser.has_mention(request.content, robot_name, request.isGroupChat):
            return StageResult.CONTINUE
        logger.warning(
            f"webhook 群聊未@拒收: robotKey={ctx.robot_key}, messageId={request.messageId}, "
            f"conversationId={request.conversationId}, "
            f"content={request.content[:50]}(len={len(request.content)})"
        )
        return StageResult.SHORT_CIRCUIT


class MentionStripStage(WebhookStage):
    """剥离群聊消息开头 @机器人名 stage (剥后空则短路)。"""

    name: ClassVar[str] = "mention_strip"

    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        剥离群聊消息开头 @机器人名; 原本非空而剥后为空则短路不发任务

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 短路/继续结果
        :rtype: StageResult
        """
        robot_name = ctx.config_entry.get("robot_name", "")
        original = ctx.request.content
        stripped = MentionParser.parse(original, robot_name, ctx.request.isGroupChat)
        if original != stripped:
            logger.info(
                f"webhook @剥离: message_id={ctx.request.messageId}, robot_name={robot_name}, "
                f"before={original[:50]}(len={len(original)}), after={stripped[:50]}(len={len(stripped)})"
            )
        if original and not stripped:
            logger.warning(
                f"webhook @剥离后为空, 短路不发任务: message_id={ctx.request.messageId}, "
                f"robot_name={robot_name}, original={original[:50]}(len={len(original)})"
            )
            return StageResult.SHORT_CIRCUIT
        ctx.request = ctx.request.model_copy(update={"content": stripped})
        return StageResult.CONTINUE


class InjectionDetectStage(WebhookStage):
    """提示词注入特征检测 stage (命中记 WARNING + 日计数, 不拦截 — spec: webhook-injection-detect)。"""

    name: ClassVar[str] = "injection_detect"

    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        对文本消息 (contentType=1) 做注入特征匹配: 命中记 WARNING 日志并递增日维度 Redis 计数, 始终放行

        检测为旁路可观测性, 非拦截: 任何情况下返回 CONTINUE, 消息照常发布任务;
        计数写入失败仅记 ERROR 不阻断 (spec: 检测组件故障不阻断业务 — 故障隔离, 非控制流);
        非 contentType=1 (如图片) 跳过匹配。

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 恒为 CONTINUE
        :rtype: StageResult
        """
        request = ctx.request
        if request.contentType != 1:
            return StageResult.CONTINUE

        categories = _match_injection_categories(request.content)
        if not categories:
            return StageResult.CONTINUE

        logger.warning(
            f"webhook 注入特征命中: categories={categories}, message_id={request.messageId}, "
            f"conversation_id={request.conversationId}, user_id={ctx.user_id}, "
            f"robot_key={ctx.robot_key}, content={request.content[:50]}(len={len(request.content)})"
        )
        try:
            redis_client = await get_redis_client()
            key = _INJECTION_COUNT_KEY.format(date=date.today().strftime("%Y%m%d"))
            counted = await redis_client.execute_lua_script("injection_count", key, _INJECTION_COUNT_TTL)
            if counted is False:
                logger.error(f"webhook 注入计数 Lua 执行失败, 跳过计数: key={key}")
        except Exception as e:
            logger.error(f"webhook 注入计数写入异常, 跳过计数: message_id={request.messageId}, error={e}")
        return StageResult.CONTINUE


class PublishStage(WebhookStage):
    """发布任务 stage (内联原 WebhookService.publish_task)。"""

    name: ClassVar[str] = "publish"

    async def process(self, ctx: WebhookContext) -> StageResult:
        """
        构造 WebhookTaskPayload 并发布到 webhook_task_stream

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 继续结果
        :rtype: StageResult
        """
        request = ctx.request
        payload = WebhookTaskPayload(
            session_id=ctx.session_id,
            agent_id=ctx.agent_id,
            robot_key=ctx.robot_key,
            send_source=ctx.send_source,
            conversation_id=request.conversationId,
            content=request.content,
            user_id=ctx.user_id,
            sender_name=ctx.sender_name,
            msg_type=request.contentType,
            pic=request.pic,
            message_id=request.messageId,
            is_group_chat=request.isGroupChat,
            client=ctx.config_entry.get("client", ""),
        )
        producer = RedisStreamProducer(stream=WEBHOOK_TASK_STREAM)
        await producer.publish_json(payload.model_dump(), stream=WEBHOOK_TASK_STREAM)
        logger.info(
            f"webhook 任务已发布: session_id={ctx.session_id}, agent_id={ctx.agent_id}, "
            f"robot_key={ctx.robot_key}, message_id={request.messageId}, "
            f"conversation_id={request.conversationId}, msg_type={request.contentType}"
        )
        return StageResult.CONTINUE


class WebhookPipeline:
    """有序 stage 责任链 (按声明顺序遍历, 遇非 CONTINUE 即返回)。"""

    def __init__(self, stages: List[WebhookStage]) -> None:
        """
        初始化责任链

        :param stages: 有序 stage 列表
        :type stages: List[WebhookStage]
        :return: None
        :rtype: None
        """
        self._stages = stages

    async def run(self, ctx: WebhookContext) -> StageResult:
        """
        顺序执行 stage, 返回第一个非 CONTINUE 的 StageResult, 全部通过则返回 CONTINUE

        :param ctx: webhook 共享上下文
        :type ctx: WebhookContext
        :return: 链上首个非 CONTINUE 结果, 或 CONTINUE
        :rtype: StageResult
        """
        for stage in self._stages:
            result = await stage.process(ctx)
            logger.info(
                f"webhook stage 完成: stage={stage.name}, result={result.value}, message_id={ctx.request.messageId}"
            )
            if result is not StageResult.CONTINUE:
                return result
        return StageResult.CONTINUE
