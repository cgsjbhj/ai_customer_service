#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversations.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 对话模块端点 (全部 POST, messages_json JSON 字段存储)

import json
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import AGENT_META, AGENT_REGISTRY, get_agent_graph
from app.api.deps import get_current_user, get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis, get_redis_client
from app.models.conversation import Conversation
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.schemas.conversation import (
    AgentPublic,
    ConversationPublic,
    CreateConversationRequest,
    DeleteConversationRequest,
    ListConversationsRequest,
    ListMessagesRequest,
    MessagePair,
    PollMessagesRequest,
    SendMessageRequest,
)
from utils.logger_setup import logger
from utils.producer import TaskPayload, create_producer
from utils.time_utils import _now_ms

router = APIRouter(tags=["conversations"])

# 异步任务生产者 (进程内单例, 连接懒加载, 由 publish_task 首次调用时建立 Redis 连接)
_message_producer = create_producer()


# ── Agent 列表 ─────────────────────────────────────────

def _get_agents() -> List[AgentPublic]:
    """从 AGENT_REGISTRY + AGENT_META 派生 Agent 列表"""
    result: List[AgentPublic] = []
    for agent_id in AGENT_REGISTRY:
        meta = AGENT_META.get(agent_id, {})
        result.append(AgentPublic(
            id=agent_id,
            name=meta.get("name", agent_id),
            icon=meta.get("icon") or None,
            description=meta.get("description") or None,
        ))
    return result


def _conv_to_public(conv: Conversation) -> ConversationPublic:
    """Conversation ORM → ConversationPublic, 从 messages_json 提取预览和消息数"""
    msgs: List[Dict] = conv.messages_json or []
    preview = msgs[-1].get("question", "")[:120] if msgs else ""
    # updated_at 用最后一次 answer_at 或当前时间 (ISO 格式)
    last_ts = msgs[-1].get("answer_at", 0) if msgs else 0
    if last_ts:
        updated_at = __import__("datetime").datetime.fromtimestamp(
            last_ts / 1000, tz=__import__("datetime").timezone.utc
        ).isoformat()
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
async def list_agents() -> ApiResponse[List[AgentPublic]]:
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
        .where(Conversation.user_id == current.id, Conversation.is_deleted == 0)
        .order_by(desc(Conversation.updated_at))
    )
    if req.agent_id:
        query = query.where(Conversation.agent_id == req.agent_id)
    query = query.limit(min(req.limit, 100))

    result = await db.execute(query)
    convs: List[Conversation] = list(result.scalars().all())
    return success([_conv_to_public(c) for c in convs])


@router.post("/conversations/create", response_model=ApiResponse[ConversationPublic])
async def create_conversation(
    req: CreateConversationRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[ConversationPublic]:
    """创建新会话"""
    conv = Conversation(
        session_id=req.session_id,
        user_id=current.id,
        agent_id=req.agent_id or "",
        title="新对话",
        messages_json=[],
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    logger.info(f"创建会话: session_id={req.session_id}, agent_id={req.agent_id}")
    return success(_conv_to_public(conv))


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
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[MessagePair]:
    """
    发送消息 (异步任务模式)
    流程: 追加占位消息对(answer='')到 messages_json → commit 到 PG → 发布 protobuf 任务到 Redis Stream
    LLM 回答由独立消费者进程异步补全, 前端通过轮询获取; 端点立即返回占位消息对
    """
    conv = await _get_user_conv(db, req.session_id, current.id)
    if conv is None:
        conv = Conversation(
            session_id=req.session_id,
            user_id=current.id,
            agent_id=req.agent_id or "",
            title="新对话",
            messages_json=[],
        )
        db.add(conv)
        await db.flush()
        logger.info(f"自动创建会话: session_id={req.session_id}, agent_id={req.agent_id}")

    # 读取当前消息列表, 计算当前最大 seq_id
    msgs: List[Dict] = list(conv.messages_json or [])
    db_max_seq = max(
        (m.get("question_seq_id", 0) for m in msgs),
        default=0,
    )
    db_max_seq = max(
        (m.get("answer_seq_id", 0) for m in msgs),
        default=db_max_seq,
    )

    # 从 Redis 获取提问序号 (原子递增, 缓存未命中时从 db_max_seq 起算)
    client = await get_redis_client()
    question_seq_id = await client.get_seq_id(req.session_id, db_max_seq)
    question_at = _now_ms()

    # Agent 标识 (消费者据此选择 graph)
    agent_id = req.agent_id or conv.agent_id or "customer_service"

    # 占位消息对: answer 暂空, answer_seq_id/answer_at/duration_ms 占位为 0, 由消费者异步补全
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

    # 更新标题和预览
    if conv.title == "新对话":
        conv.title = req.content[:10] or "新对话"

    # 占位消息先持久化, 消费者据此读取历史并定位补全项
    await db.commit()
    await db.refresh(conv)

    # 发布异步任务 (request_id 由 TaskPayload.build 从当前请求上下文注入, 贯穿消费者日志)
    payload = TaskPayload.build(
        session_id=req.session_id,
        agent_id=agent_id,
        user_id=current.id,
        question_seq_id=question_seq_id,
        question=req.content,
        question_at=question_at,
    )
    try:
        await _message_producer.publish_task(payload)
    except Exception as exc:
        logger.error(
            f"异步任务发布失败: session_id={req.session_id}, agent={agent_id}, q_seq={question_seq_id}"
        )
        raise AppException(ErrorCode.INTERNAL_ERROR, "消息发布失败") from exc

    logger.info(
        f"发布异步任务: session_id={req.session_id}, agent={agent_id}, q_seq={question_seq_id}"
    )
    return success(MessagePair(**pair))


@router.post("/conversations/messages/poll", response_model=ApiResponse[List[MessagePair]])
async def poll_messages(
    req: PollMessagesRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[List[MessagePair]]:
    """
    轮询新消息 (异步任务补全结果)
    优先读取未读缓存 (Redis Hash answer:unread:{session_id}), 筛选 answer_seq_id > after_seq_id
    并删除已读字段; 缓存未命中时回退 PG, 过滤 answer_seq_id > after_seq_id 且 answer 非空的消息。
    """
    pairs: List[MessagePair] = await _poll_from_unread(req.session_id, req.after_seq_id)
    if pairs:
        return success(pairs)

    # 缓存未命中, 回退 PostgreSQL
    conv = await _get_user_conv(db, req.session_id, current.id)
    if conv is None:
        return success([])
    pg_pairs: List[MessagePair] = [
        MessagePair(**m)
        for m in (conv.messages_json or [])
        if m.get("answer_seq_id", 0) > req.after_seq_id and m.get("answer")
    ]
    return success(pg_pairs)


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
    """按 session_id 和 user_id 查询会话"""
    result = await db.execute(
        select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.user_id == user_id,
            Conversation.is_deleted == 0,
        )
    )
    return result.scalar_one_or_none()


async def _poll_from_unread(session_id: str, after_seq_id: int) -> List[MessagePair]:
    """
    从未读缓存读取并消费新消息: 筛选 answer_seq_id > after_seq_id, 删除已读字段

    :param session_id: 会话 ID
    :type session_id: str
    :param after_seq_id: 仅返回 answer_seq_id 大于此值的消息
    :type after_seq_id: int
    :return: 命中的新消息列表 (按 answer_seq_id 升序); 缓存无新消息时返回空列表
    :rtype: List[MessagePair]
    """
    r = await get_redis()
    key = f"answer:unread:{session_id}"
    raw: Dict[str, str] = await r.hgetall(key)
    if not raw:
        return []

    pairs: List[MessagePair] = []
    read_fields: List[str] = []
    for field, value in raw.items():
        try:
            pair_dict = json.loads(value)
        except (TypeError, ValueError):
            continue
        if int(pair_dict.get("answer_seq_id", 0)) > after_seq_id:
            pairs.append(MessagePair(**pair_dict))
            read_fields.append(field)

    # 删除已读字段, 避免重复下发
    if read_fields:
        await r.hdel(key, *read_fields)

    pairs.sort(key=lambda p: p.answer_seq_id)
    return pairs


async def _call_agent(
    agent_id: str,
    session_id: str,
    user_id: int,
    history_pairs: List[Dict],
) -> str:
    """调用 Agent 生成回复, 从 history_pairs 构建 LangChain 消息列表"""
    try:
        from langchain_core.messages import AIMessage, HumanMessage

        lc_messages = []
        for pair in history_pairs:
            lc_messages.append(HumanMessage(content=pair.get("question", "")))
            lc_messages.append(AIMessage(content=pair.get("answer", "")))

        graph = get_agent_graph(agent_id)
        result = await graph.ainvoke({
            "messages": lc_messages,
            "session_id": session_id,
            "agent_id": agent_id,
            "user_id": user_id,
        })

        final_messages = result.get("messages", [])
        if final_messages:
            last = final_messages[-1] if not isinstance(final_messages, list) else final_messages[-1]
            if hasattr(last, "content"):
                return last.content

        return "抱歉，我暂时无法回复这个问题。"

    except ValueError as exc:
        logger.error(f"Agent 调用失败: {exc}")
        return f"系统错误: {exc}"
    except Exception as exc:
        logger.error(f"Agent 调用异常: {exc}", exc_info=True)
        return "系统繁忙，请稍后再试。"
