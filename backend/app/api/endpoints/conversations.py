#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversations.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 对话模块端点 (全部 POST, messages_json JSON 字段存储)

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import AGENT_META, AGENT_REGISTRY
from app.api.deps import get_current_user, get_current_user_optional, get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis_client
from app.core.webhook_config import webhook_config
from app.models.conversation import Conversation
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.schemas.conversation import (
    AgentPublic,
    ConversationPublic,
    DeleteConversationRequest,
    ListConversationsRequest,
    ListMessagesRequest,
    MessagePair,
    SendMessageRequest,
)
from app.schemas.webhook import WebhookRequest
from app.services.webhook_pipeline import (
    ImageMergeStage,
    InjectionDetectStage,
    MentionGateStage,
    MentionStripStage,
    PublishStage,
    StageResult,
    WebhookContext,
    WebhookPipeline,
)
from app.services.webhook_service import WebhookService
from utils.logger_setup import logger
from utils.producer import TaskPayload, create_producer
from utils.time_utils import _now_ms

# 恢复 IP 白名单时需: ① 取消下方 _send_message_webhook 中白名单校验的注释 ② 恢复 settings import

router = APIRouter(tags=["conversations"])

# 异步任务生产者 (进程内单例, 连接懒加载, 由 publish_task 首次调用时建立 Redis 连接)
_message_producer = create_producer()


# ── Agent 列表 ─────────────────────────────────────────


def _get_agents() -> List[AgentPublic]:
    """从 AGENT_REGISTRY + AGENT_META 派生 Agent 列表"""
    result: List[AgentPublic] = []
    for agent_id in AGENT_REGISTRY:
        meta = AGENT_META.get(agent_id, {})
        result.append(
            AgentPublic(
                id=agent_id,
                name=meta.get("name", agent_id),
                icon=meta.get("icon") or None,
                description=meta.get("description") or None,
            )
        )
    return result


def _conv_to_public(conv: Conversation) -> ConversationPublic:
    """Conversation ORM → ConversationPublic, 从 messages_json 提取预览和消息数"""
    msgs: List[Dict] = conv.messages_json or []
    preview = msgs[-1].get("question", "")[:120] if msgs else ""
    # updated_at 用最后一次 answer_at 或当前时间 (ISO 格式)
    last_ts = msgs[-1].get("answer_at", 0) if msgs else 0
    if last_ts:
        updated_at = (
            __import__("datetime")
            .datetime.fromtimestamp(last_ts / 1000, tz=__import__("datetime").timezone.utc)
            .isoformat()
        )
    else:
        updated_at = conv.updated_at.isoformat()

    return ConversationPublic(
        id=conv.id,
        session_id=conv.session_id,
        agent_id=conv.agent_id or None,
        title=conv.title,
        preview=preview,
        updated_at=updated_at,
        message_count=len(msgs),
        messages=[MessagePair(**m) for m in msgs],
    )


# ── Endpoints ───────────────────────────────────────────


@router.post("/agents/list", response_model=ApiResponse[List[AgentPublic]])
async def list_agents(
    current: User = Depends(get_current_user),
) -> ApiResponse[List[AgentPublic]]:
    """获取 Agent 列表 (仅返回已注册的 agent)"""
    return success(_get_agents())


@router.post("/conversations/list", response_model=ApiResponse[List[ConversationPublic]])
async def list_conversations(
    req: ListConversationsRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[List[ConversationPublic]]:
    """获取当前用户的会话列表"""
    query = (
        select(Conversation)
        .where(Conversation.user_id == str(current.id), Conversation.is_deleted == 0)
        .order_by(desc(Conversation.updated_at))
    )
    if req.agent_id:
        query = query.where(Conversation.agent_id == req.agent_id)
    query = query.limit(min(req.limit, 100))

    result = await db.execute(query)
    convs: List[Conversation] = list(result.scalars().all())
    return success([_conv_to_public(c) for c in convs])


@router.post("/conversations/messages/list", response_model=ApiResponse[List[MessagePair]])
async def list_messages(
    req: ListMessagesRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[List[MessagePair]]:
    """获取指定会话的消息历史"""
    conv = await _get_user_conv(db, req.session_id, current.id)
    if conv is None:
        return success([])
    return success([MessagePair(**m) for m in (conv.messages_json or [])])


@router.post("/conversations/messages/send", response_model=ApiResponse[MessagePair])
async def send_message(
    req: SendMessageRequest,
    request: Request,
    current: Optional[User] = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[MessagePair]:
    """
    发送消息 (双模式: JWT + webhook 匿名)
    - robotKey 存在: webhook 匿名模式 (IP 白名单校验 + 会话映射 + 任务发布)
    - robotKey 不存在: 现有 JWT 认证模式
    """
    if req.robotKey:
        return await _send_message_webhook(req, request, db)
    if current is None:
        raise AppException(ErrorCode.UNAUTHORIZED, "未提供有效的认证信息", status_code=401)
    return await _send_message_jwt(req, current, db)


async def _send_message_jwt(
    req: SendMessageRequest,
    current: User,
    db: AsyncSession,
) -> ApiResponse[MessagePair]:
    """
    JWT 模式: 追加占位消息对 → commit → 发布 protobuf 任务到 Redis Stream
    """
    if not req.session_id:
        raise AppException(ErrorCode.INVALID_REQUEST, "session_id 不能为空", status_code=400)
    if not req.content:
        raise AppException(ErrorCode.INVALID_REQUEST, "content 不能为空", status_code=400)

    conv = await _get_user_conv(db, req.session_id, current.id)
    if conv is None:
        conv = Conversation(
            session_id=req.session_id,
            user_id=str(current.id),
            agent_id=req.agent_id or "",
            title="新对话",
            messages_json=[],
        )
        db.add(conv)
        await db.flush()
        logger.info(f"自动创建会话: session_id={req.session_id}, agent_id={req.agent_id}")

    msgs: List[Dict] = list(conv.messages_json or [])
    db_max_seq = max(
        (m.get("question_seq_id", 0) for m in msgs),
        default=0,
    )
    db_max_seq = max(
        (m.get("answer_seq_id", 0) for m in msgs),
        default=db_max_seq,
    )

    client = await get_redis_client()
    question_seq_id = await client.get_seq_id(req.session_id, db_max_seq)
    question_at = _now_ms()

    agent_id = req.agent_id or conv.agent_id or "customer_service"

    pair = {
        "question_seq_id": question_seq_id,
        "question": req.content,
        "question_at": question_at,
        "answer_seq_id": 0,
        "answer": "",
        "answer_at": 0,
        "duration_ms": 0,
    }
    msgs.append(pair)
    conv.messages_json = msgs

    if conv.title == "新对话":
        conv.title = req.content[:10] or "新对话"

    await db.commit()
    await db.refresh(conv)

    payload = TaskPayload.build(
        session_id=req.session_id,
        agent_id=agent_id,
        user_id=current.id,
        question_seq_id=question_seq_id,
        question=req.content,
        question_at=question_at,
        callback_url=req.callback_url,
    )
    try:
        await _message_producer.publish_task(payload)
    except Exception as exc:
        logger.error(f"异步任务发布失败: session_id={req.session_id}, agent={agent_id}, q_seq={question_seq_id}")
        raise AppException(ErrorCode.INTERNAL_ERROR, "消息发布失败") from exc

    logger.info(f"发布异步任务: session_id={req.session_id}, agent={agent_id}, q_seq={question_seq_id}")
    return success(MessagePair(**pair))


# webhook 事件类型白名单: 仅消息类推送进入处理链, 其余 (robot.login 等) 礼貌拒收防 500 重推。
# 暂仅 chat.message —— message.image 不放行, 图片两段式链路停用 (恢复时加回即可)。
_WEBHOOK_ALLOWED_TYPES = frozenset({"chat.message"})
# 消息形态白名单: 1=普通文本, 7=图片占位 (图片链路恢复依赖此放行, 停用期间由 ImageMergeStage 缓存短路);
# 1011=系统通知 (进群/撤回等提示语, type 仍为 chat.message, 事件类型白名单拦不住)
_WEBHOOK_ALLOWED_CONTENT_TYPES = frozenset({1, 7})


async def _send_message_webhook(
    req: SendMessageRequest,
    request: Request,
    db: AsyncSession,
) -> ApiResponse[MessagePair]:
    """
    Webhook 模式: 回声拒收 → 事件类型准入 → 消息形态准入 → IP 白名单 → robotKey 映射 → 会话映射 → 责任链
    """
    # 回声拒收置于一切校验之前 (含 IP 白名单): gm- 前缀为本系统机器人发出消息被有机云回推,
    # 判断零成本且不依赖来源 IP —— 若置于白名单之后, 白名单恢复后回声来源 IP 解析失败会 403,
    # 非 2xx 将诱发平台对回声消息的重推风暴; 返回 200 空 pair 是"礼貌拒绝"
    if (req.messageId or "").startswith("gm-"):
        logger.warning(
            f"webhook 回声消息拒收: messageId={req.messageId}, robotKey={req.robotKey}, "
            f"conversationId={req.conversationId}"
        )
        return success(_empty_pair())

    # 事件类型白名单准入 (2026-09-16 生产事故): 有机云会推送 robot.login 等非消息事件 (无 conversationId),
    # 进入消息链会在 WebhookRequest 构造时 pydantic 校验失败 500, 非 2xx 诱发平台重推; 置于
    # resolve_session 之前同时杜绝为无会话事件创建 webhook:session:None 脏映射。
    # 暂仅放行 chat.message (图片链路停用, 恢复时将 "message.image" 加回白名单);
    # 拒收 warning 含 type, 是观察有机云推送类型、后续扩白的唯一窗口。
    if req.type not in _WEBHOOK_ALLOWED_TYPES:
        logger.warning(
            f"webhook 事件类型拒收: type={req.type}, robotKey={req.robotKey}, "
            f"messageId={req.messageId}, conversationId={req.conversationId}"
        )
        return success(_empty_pair())

    # 消息形态白名单准入: 系统通知 (contentType=1011, 如「接单助理14加入了群聊」「该消息已被撤回」) 的
    # type 仍是 chat.message, 事件类型白名单拦不住, 会被当普通消息发布任务诱发机器人对通知回话
    # (2026-09-16 生产日志); 只接普通消息形态, 未知 contentType 默认拒 (与事件类型白名单同哲学),
    # 拒收 warning 含 contentType 与 content 片段, 是观察有机云推送形态、后续扩白的唯一窗口。
    # contentType 缺省兜底 1 (对齐下方 WebhookRequest 构造的 or 1 默认)。
    if (req.contentType or 1) not in _WEBHOOK_ALLOWED_CONTENT_TYPES:
        rejected_content = req.content or ""
        logger.warning(
            f"webhook 消息形态拒收: contentType={req.contentType}, robotKey={req.robotKey}, "
            f"messageId={req.messageId}, conversationId={req.conversationId}, "
            f"content={rejected_content[:50]}(len={len(rejected_content)})"
        )
        return success(_empty_pair())

    # 取真实客户端 IP: 经 ingress 转发后 TCP 对端是 ingress pod, 真实来源在 X-Forwarded-For 链上
    # (信任前提: pod 不直接暴露公网, 流量必经 ingress, 外部无法伪造 XFF)
    xff_chain = request.headers.get("X-Forwarded-For", "")
    x_real_ip = request.headers.get("X-Real-IP", "")
    forwarded = xff_chain.split(",")[0].strip()
    peer_host = request.client.host if request.client else "unknown"
    client_host = forwarded or peer_host
    logger.info(
        f"webhook 来源 IP 解析: xff_chain=[{xff_chain}], x_real_ip=[{x_real_ip}], "
        f"peer={peer_host}, resolved={client_host}"
    )
    # TODO: 临时禁用 IP 白名单 (2026-09-08 排障): 有机云真实 IP 被公司 LB + ingress 双跳覆盖,
    #       XFF 取到的只有网关 IP; 待 ingress 开启 use-forwarded-headers 透传后恢复校验
    # whitelist = settings.WEBHOOK_IP_WHITELIST
    # if whitelist and client_host not in whitelist:
    #     logger.warning(f"webhook IP 白名单拒绝: ip={client_host}")
    #     raise AppException(ErrorCode.FORBIDDEN, "IP 不在白名单内", status_code=403)

    content_text = req.content or ""
    logger.info(
        f"webhook 请求进入: robotKey={req.robotKey}, conversationId={req.conversationId}, "
        f"type={req.type}, messageId={req.messageId}, contentType={req.contentType}, "
        f"isGroupChat={req.isGroupChat}, pic={'yes' if req.pic else 'no'}, "
        f"content={content_text[:50]}(len={len(content_text)}), ip={client_host}"
    )

    config_entry = webhook_config.resolve(req.robotKey)
    if config_entry is None:
        logger.warning(f"webhook robotKey 未定义: robotKey={req.robotKey}")
        raise AppException(ErrorCode.INVALID_REQUEST, "未定义的接入源", status_code=400)

    agent_id = config_entry.get("agent_id")
    send_source = config_entry.get("send_source")
    if not (agent_id and send_source):
        raise AppException(ErrorCode.INVALID_REQUEST, "未定义的接入源", status_code=400)

    svc = WebhookService()
    session_id = await svc.resolve_session(req.conversationId)

    webhook_req = WebhookRequest(
        robotKey=req.robotKey,
        conversationId=req.conversationId,
        content=req.content or "",
        contentType=req.contentType or 1,
        isGroupChat=req.isGroupChat or False,
        type=req.type or "chat.message",
        pic=req.pic or "",
        messageId=req.messageId or "",
        senderName=req.senderName or "",
        senderId=req.senderId or "",
    )

    ctx = WebhookContext(
        config_entry=config_entry,
        agent_id=agent_id,
        send_source=send_source,
        robot_key=req.robotKey,
        session_id=session_id,
        user_id=_parse_sender_id(req.senderId),
        sender_name=req.senderName or "",
        request=webhook_req,
    )

    # mention_gate 置于 mention_strip 之前 (strip 会剥掉 @前缀销毁判定证据); injection_detect
    # 置于 mention_strip 之后 (@剥离后才是最终进入 LLM 的文本)、publish 之前 (覆盖全部最终发布任务)
    pipeline = WebhookPipeline(
        [ImageMergeStage(), MentionGateStage(), MentionStripStage(), InjectionDetectStage(), PublishStage()]
    )
    result = await pipeline.run(ctx)
    logger.info(
        f"webhook 责任链完成: result={result.value}, robotKey={req.robotKey}, "
        f"conversationId={req.conversationId}, session_id={session_id}"
    )

    if result is StageResult.CONTINUE:
        return success(
            MessagePair(
                question_seq_id=0,
                question=ctx.request.content,
                question_at=_now_ms(),
                answer_seq_id=0,
                answer="",
                answer_at=0,
                duration_ms=0,
            )
        )

    return success(_empty_pair())


def _parse_sender_id(sender_id: Optional[str]) -> int:
    """
    senderId 字符串转 int (Decision 14): 空/非数字兜底 0 并记 warning

    :param sender_id: 外部系统 senderId (可为空)
    :type sender_id: Optional[str]
    :return: int 形式的 senderId, 异常时返回 0
    :rtype: int
    """
    if not sender_id:
        return 0
    try:
        return int(sender_id)
    except ValueError:
        logger.warning(f"webhook senderId 非数字, 兜底 0: senderId={sender_id}")
        return 0


def _empty_pair() -> MessagePair:
    """
    构造占位空消息对 (短路/挂起时的占位响应)

    :return: 空消息对
    :rtype: MessagePair
    """
    return MessagePair(
        question_seq_id=0,
        question="",
        question_at=0,
        answer_seq_id=0,
        answer="",
        answer_at=0,
        duration_ms=0,
    )


@router.post("/conversations/delete", response_model=ApiResponse[dict])
async def delete_conversation(
    req: DeleteConversationRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[dict]:
    """删除会话 (清空消息 + 标记删除 + 清除 Redis 缓存)"""
    conv = await _get_user_conv(db, req.session_id, current.id)
    if conv is None:
        return success({"deleted": False, "reason": "会话不存在或已删除"})

    conv.messages_json = []
    conv.is_deleted = 1
    await db.commit()
    client = await get_redis_client()
    await client.clear_seq_cache(req.session_id)

    logger.info(f"删除会话: session_id={req.session_id}")
    return success({"deleted": True})


# ── 辅助函数 ─────────────────────────────────────────


async def _get_user_conv(db: AsyncSession, session_id: str, user_id: int) -> Optional[Conversation]:
    """按 session_id 和 user_id 查询会话 (user_id 列为字符串, 比较前转 str)"""
    result = await db.execute(
        select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.user_id == str(user_id),
            Conversation.is_deleted == 0,
        )
    )
    return result.scalar_one_or_none()
