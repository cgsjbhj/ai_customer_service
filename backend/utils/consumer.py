#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: consumer.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: Redis Streams 异步任务消费者 - 消费 task_stream + knowledge_import_stream

import json
import os
from typing import Any, Dict, List, Optional

import httpx
from faststream import Context
from faststream.redis import RedisBroker, StreamSub
from faststream.redis.message import RedisStreamMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runner import call_agent
from app.core.database import AsyncSessionLocal
from app.core.redis import get_redis_client
from app.models.conversation import Conversation
from app.repositories.conversation import ConversationRepository
from app.services.knowledge_service import execute_import
from utils.constants import (
    CONSUMER_GROUP,
    DEFAULT_REDIS_URL,
    KNOWLEDGE_IMPORT_GROUP,
    KNOWLEDGE_IMPORT_STREAM,
    PERSIST_GROUP,
    PERSIST_STREAM,
    TASK_STREAM,
)
from utils.logger_setup import logger, set_request_id
from utils.serializers import deserialize_task_message
from utils.time_utils import _now_ms

# 消费者名称 (动态, 使用进程 PID 做标识)
CONSUMER_NAME = f"gm-worker-{os.getpid()}"
KNOWLEDGE_CONSUMER_NAME = f"gm-knowledge-worker-{os.getpid()}"
PERSIST_CONSUMER_NAME = f"gm-persist-worker-{os.getpid()}"

# 注: 验收要点要求 batch=True / max_msgs=100, 但 FastStream 0.7 的 RedisBatchStreamParser 在
# parse 阶段对 list[bytes] 执行 dump_json 会抛 UnicodeDecodeError (protobuf 二进制负载不可 JSON 序列化),
# 故采用 batch=False 单条消费; 逐条处理 + 逐条 XACK + 失败留 PEL 的可靠性语义完整保留。
broker = RedisBroker(os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL))


# ── 会话回答消费者 ──────────────────────────────────


@broker.subscriber(
    stream=StreamSub(
        TASK_STREAM,
        group=CONSUMER_GROUP,
        consumer=CONSUMER_NAME,
        polling_interval=5000,  # 验收 max_timeout=5000 (ms), 作为 XREADGROUP block
    )
)
async def handle_task(
    body: bytes,
    message: RedisStreamMessage = Context("message"),
) -> None:
    """
    单条消费任务消息: 反序列化 → 调 Agent → 回写 PG → 写未读缓存 → 手动 XACK

    成功后手动 ack (XACK 单条, 移出 PEL); 处理失败则 _consume_one 抛出异常,
    由 FastStream (REJECT_ON_ERROR) 不确认, 消息留 PEL 待重试。

    :param body: TaskMessage protobuf 字节串 (FastStream 解码后的消息体)
    :type body: bytes
    :param message: 原始 Stream 消息对象 (含 message_ids/channel, 用于 XACK)
    :type message: RedisStreamMessage
    """
    await _consume_one(body)
    # 手动逐条 XACK; broker._connection 为 broker 连接后的底层 Redis 客户端
    await message.ack(broker._connection, CONSUMER_GROUP)  # noqa: SLF001


async def _consume_one(body: bytes) -> None:
    """
    处理单条任务: 反序列化 → 注入 request-id → 读 PG 历史 → 调 Agent → 回写 PG 补全 → 写未读缓存

    :param body: TaskMessage protobuf 字节串
    :type body: bytes
    """
    task = deserialize_task_message(body)
    set_request_id(task.request_id)

    logger.info(f"开始消费: session_id={task.session_id}, q_seq={task.question_seq_id}")
    start_ms = _now_ms()

    async with AsyncSessionLocal() as db:
        conv = await _get_conv(db, task.session_id, task.user_id)
        if conv is None:
            logger.warning(f"会话不存在, 跳过: session_id={task.session_id}")
            return

        msgs: List[Dict[str, Any]] = list(conv.messages_json or [])
        # 历史问答: 排除当前占位项且仅取已补全 (answer 非空) 的对
        history: List[Dict[str, Any]] = [
            m for m in msgs if m.get("question_seq_id") != task.question_seq_id and m.get("answer")
        ]

        reply = await call_agent(task.agent_id, task.session_id, task.user_id, history, task.question)

        # 分配 answer 序号 (原子递增)
        db_max_seq = max((m.get("question_seq_id", 0) for m in msgs), default=0)
        db_max_seq = max((m.get("answer_seq_id", 0) for m in msgs), default=db_max_seq)
        redis_client = await get_redis_client()
        answer_seq_id = await redis_client.get_seq_id(task.session_id, db_max_seq)
        answer_at = _now_ms()
        duration_ms = answer_at - start_ms

        # 补全对应占位项 (按 question_seq_id 定位)
        completed: Optional[Dict[str, Any]] = None
        for m in msgs:
            if m.get("question_seq_id") == task.question_seq_id:
                m["answer"] = reply
                m["answer_seq_id"] = answer_seq_id
                m["answer_at"] = answer_at
                m["duration_ms"] = duration_ms
                completed = m
                break
        conv.messages_json = msgs
        await db.commit()

    if completed is None:
        logger.warning(f"未找到占位项, 无法补全: session_id={task.session_id}, q_seq={task.question_seq_id}")
        return

    # webhook 回调 (外部系统异步取回答); 无 callback_url 则跳过
    if task.callback_url:
        await _invoke_callback(task.callback_url, task.session_id, completed)

    logger.info(
        f"消费完成: session_id={task.session_id}, q_seq={task.question_seq_id}, "
        f"a_seq={answer_seq_id}, duration={duration_ms}ms"
    )


async def _invoke_callback(callback_url: str, session_id: str, pair: Dict[str, Any]) -> None:
    """
    向外部系统 webhook 回调补全后的消息对 (POST), 失败仅记日志不抛出 (不阻塞 Stream 消费)

    :param callback_url: 回调 URL
    :type callback_url: str
    :param session_id: 会话 ID
    :type session_id: str
    :param pair: 补全后的消息对字典
    :type pair: Dict[str, Any]
    """
    payload: Dict[str, Any] = {"session_id": session_id, **pair}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(callback_url, json=payload)
        if resp.status_code >= 400:
            logger.error(f"webhook 回调非 2xx: url={callback_url}, status={resp.status_code}")
    except Exception as exc:
        logger.error(f"webhook 回调失败: url={callback_url}, err={exc}")


async def _get_conv(db: AsyncSession, session_id: str, user_id: int) -> Optional[Conversation]:
    """
    按 session_id + user_id 查询未删除的会话

    :param db: 数据库会话
    :type db: AsyncSession
    :param session_id: 会话 ID
    :type session_id: str
    :param user_id: 用户 ID
    :type user_id: int
    :return: 会话对象, 不存在返回 None
    :rtype: Optional[Conversation]
    """
    result = await db.execute(
        select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.user_id == user_id,
            Conversation.is_deleted == 0,
        )
    )
    return result.scalar_one_or_none()


# ── 对话消息持久化消费者 ──────────────────────────────────


@broker.subscriber(
    stream=StreamSub(
        PERSIST_STREAM,
        group=PERSIST_GROUP,
        consumer=PERSIST_CONSUMER_NAME,
        polling_interval=5000,
    )
)
async def handle_persist(
    body: str,
    message: RedisStreamMessage = Context("message"),
) -> None:
    """
    对话消息持久化消费者: JSON 任务 → 行锁追加 messages_json → 手动 XACK

    :param body: JSON 编码的持久化任务 (session_id / user_id / pair)
    :type body: str
    :param message: 原始 Stream 消息对象
    :type message: RedisStreamMessage
    """
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        logger.error(f"持久化任务反序列化失败: {str(body)[:200]}")
        await message.ack(broker._connection, PERSIST_GROUP)  # noqa: SLF001
        return
    async with AsyncSessionLocal() as db:
        await ConversationRepository(db).append_message(payload["session_id"], payload["user_id"], payload["pair"])
        await db.commit()
    await message.ack(broker._connection, PERSIST_GROUP)  # noqa: SLF001


# ── 知识库导入消费者 ──────────────────────────────────


@broker.subscriber(
    stream=StreamSub(
        KNOWLEDGE_IMPORT_STREAM,
        group=KNOWLEDGE_IMPORT_GROUP,
        consumer=KNOWLEDGE_CONSUMER_NAME,
        polling_interval=5000,
    )
)
async def handle_knowledge_import(
    body: str,
    message: RedisStreamMessage = Context("message"),
) -> None:
    """
    知识库导入消费者: 接收 JSON 任务 → 调 execute_import → 删除临时文件 → XACK
    :param body: JSON 编码的任务消息 (FastStream 以 str 传递)
    :param message: 原始 Stream 消息对象
    """
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        logger.error(f"知识库导入任务反序列化失败: {str(body)[:200]}")
        await message.ack(broker._connection, KNOWLEDGE_IMPORT_GROUP)
        return

    task_id = payload.get("task_id", "?")
    file_path = payload.get("file_path", "")
    file_name = payload.get("file_name", "")
    uploader = payload.get("uploader", "")
    knowledge_base_id = payload.get("knowledge_base_id", "")
    business_module = payload.get("business_module", "")

    logger.info(f"开始知识库导入: task_id={task_id}, file={file_name}, uploader={uploader}")

    try:
        result = await execute_import(
            file_path=file_path,
            file_name=file_name,
            uploader=uploader,
            knowledge_base_id=knowledge_base_id,
            business_module=business_module,
        )
        logger.info(
            f"知识库导入完成: task_id={task_id}, total={result.total}, "
            f"success={result.success}, skipped={result.skipped}"
        )
        if result.errors:
            for err in result.errors:
                logger.warning(f"  {err}")
    except Exception as e:
        logger.error(f"知识库导入失败: task_id={task_id}, error={e}", exc_info=True)
    finally:
        # 无论成功失败, 清理临时文件
        try:
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
                logger.info(f"已删除临时文件: {file_path}")
        except OSError as e:
            logger.warning(f"删除临时文件失败: {file_path}, error={e}")

        # XACK 标记已消费
        await message.ack(broker._connection, KNOWLEDGE_IMPORT_GROUP)
