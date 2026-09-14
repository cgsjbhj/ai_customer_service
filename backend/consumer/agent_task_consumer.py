#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: agent_task_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 消费 Agent Protobuf 任务并补全会话回答及执行 webhook 回调

from typing import Any, ClassVar, Dict, List, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runner import call_agent
from app.core.database import AsyncSessionLocal
from app.core.redis import get_redis_client
from app.models.conversation import Conversation
from consumer.base_consumer import BaseConsumer
from consumer.queue_names import AGENT_TASK_QUEUE
from proto.task_message_pb2 import TaskMessage
from utils.logger_setup import logger, set_request_id
from utils.serializers import deserialize_task_message
from utils.time_utils import _now_ms


class AgentTaskConsumer(BaseConsumer):
    """消费 Agent 任务并把回答补全到会话。"""

    queue_name: ClassVar[str] = AGENT_TASK_QUEUE
    # 多 worker 并发: 单条消息处理超时/hang 时, 其他 worker 仍可推进, 避免队列整体冻结
    max_workers: ClassVar[int] = 200

    def unpack_message(self, raw_message: bytes) -> TaskMessage:
        """
        将 Protobuf 字节解包并校验 Agent 任务契约
        :param raw_message: TaskMessage Protobuf 字节串
        :type raw_message: bytes
        :return: 解包后的 Agent 任务
        :rtype: TaskMessage
        :raises ValueError: 当任务缺少必要业务字段时
        """
        task = deserialize_task_message(raw_message)
        if not task.session_id:
            raise ValueError("Agent 任务缺少 session_id")
        if not task.agent_id:
            raise ValueError("Agent 任务缺少 agent_id")
        if task.user_id <= 0:
            raise ValueError("Agent 任务 user_id 必须大于 0")
        if task.question_seq_id <= 0:
            raise ValueError("Agent 任务 question_seq_id 必须大于 0")
        return task

    async def process_message(self, payload: Any) -> None:
        """
        调用 Agent、补全会话回答并执行可选 webhook
        :param payload: 已解包的 TaskMessage
        :type payload: Any
        :return: None
        :rtype: None
        """
        task: TaskMessage = payload
        set_request_id(task.request_id)

        logger.info(f"开始消费: session_id={task.session_id}, q_seq={task.question_seq_id}")
        start_ms = _now_ms()

        async with AsyncSessionLocal() as db:
            conversation = await _get_conversation(db, task.session_id, task.user_id)
            if conversation is None:
                logger.warning(f"会话不存在, 跳过: session_id={task.session_id}")
                return

            messages: List[Dict[str, Any]] = list(conversation.messages_json or [])
            history: List[Dict[str, Any]] = [
                message
                for message in messages
                if message.get("question_seq_id") != task.question_seq_id and message.get("answer")
            ]
            reply = await call_agent(task.agent_id, task.session_id, task.user_id, history, task.question)

            database_max_sequence = max((message.get("question_seq_id", 0) for message in messages), default=0)
            database_max_sequence = max(
                (message.get("answer_seq_id", 0) for message in messages),
                default=database_max_sequence,
            )
            redis_client = await get_redis_client()
            answer_sequence_id = await redis_client.get_seq_id(task.session_id, database_max_sequence)
            answer_at = _now_ms()
            duration_ms = answer_at - start_ms

            completed_pair: Optional[Dict[str, Any]] = None
            for message in messages:
                if message.get("question_seq_id") == task.question_seq_id:
                    message["answer"] = reply
                    message["answer_seq_id"] = answer_sequence_id
                    message["answer_at"] = answer_at
                    message["duration_ms"] = duration_ms
                    completed_pair = message
                    break
            conversation.messages_json = messages
            await db.commit()

        if completed_pair is None:
            logger.warning(f"未找到占位项, 无法补全: session_id={task.session_id}, q_seq={task.question_seq_id}")
            return

        if task.callback_url:
            await invoke_callback(task.callback_url, task.session_id, completed_pair)

        logger.info(
            f"消费完成: session_id={task.session_id}, q_seq={task.question_seq_id}, "
            f"a_seq={answer_sequence_id}, duration={duration_ms}ms"
        )


async def invoke_callback(callback_url: str, session_id: str, pair: Dict[str, Any]) -> None:
    """
    向外部系统发送补全后的消息对，回调失败只记录日志
    :param callback_url: 回调 URL
    :type callback_url: str
    :param session_id: 会话 ID
    :type session_id: str
    :param pair: 补全后的消息对
    :type pair: Dict[str, Any]
    :return: None
    :rtype: None
    """
    payload: Dict[str, Any] = {"session_id": session_id, **pair}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(callback_url, json=payload)
        if response.status_code >= 400:
            logger.error(f"webhook 回调非 2xx: url={callback_url}, status={response.status_code}")
    except Exception as exc:
        logger.error(f"webhook 回调失败: url={callback_url}, err={exc}")


async def _get_conversation(db: AsyncSession, session_id: str, user_id: int) -> Optional[Conversation]:
    """
    按会话 ID 和用户 ID 查询未删除会话 (user_id 列为字符串, protobuf 契约保持 int, 比较前转 str)
    :param db: 数据库会话
    :type db: AsyncSession
    :param session_id: 会话 ID
    :type session_id: str
    :param user_id: 用户 ID (protobuf int64)
    :type user_id: int
    :return: 会话对象，不存在时返回 None
    :rtype: Optional[Conversation]
    """
    result = await db.execute(
        select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.user_id == str(user_id),
            Conversation.is_deleted == 0,
        )
    )
    return result.scalar_one_or_none()
