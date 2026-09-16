#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_pipeline.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: Webhook 消息处理责任链 — StageResult/WebhookContext/WebhookStage/WebhookPipeline 及本 change 三个 stage

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar, Dict, List

from app.core.redis import get_redis_client
from app.schemas.webhook import WebhookRequest, WebhookTaskPayload
from app.utils.mention_parser import MentionParser
from utils.constants import WEBHOOK_TASK_STREAM
from utils.logger_setup import logger
from utils.producer import RedisStreamProducer

_IMAGE_CACHE_KEY = "webhook:image:{message_id}"
_IMAGE_CACHE_TTL = 600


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
