#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversation_persistence_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 消费 JSON 对话持久化任务并通过行锁追加会话消息

import json
from typing import Any, ClassVar, Dict

from app.core.database import AsyncSessionLocal
from app.repositories.conversation import ConversationRepository
from consumer.base_consumer import BaseConsumer
from consumer.queue_names import CONVERSATION_PERSIST_QUEUE


class ConversationPersistenceConsumer(BaseConsumer):
    """消费 JSON 持久化任务并在事务中追加会话消息。"""

    queue_name: ClassVar[str] = CONVERSATION_PERSIST_QUEUE
    max_workers: ClassVar[int] = 500

    def unpack_message(self, raw_message: bytes) -> Dict[str, Any]:
        """
        解包并校验对话持久化 JSON 契约
        :param raw_message: JSON 编码的原始消息
        :type raw_message: bytes
        :return: 对话持久化任务字典
        :rtype: Dict[str, Any]
        :raises ValueError: 当消息不符合持久化任务契约时
        """
        payload = json.loads(raw_message)
        if not isinstance(payload, dict):
            raise ValueError("持久化任务必须是 JSON 对象")

        session_id = payload.get("session_id")
        user_id = payload.get("user_id")
        pair = payload.get("pair")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("持久化任务缺少有效 session_id")
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("持久化任务缺少有效 user_id")
        if not isinstance(pair, dict):
            raise ValueError("持久化任务缺少有效 pair")
        return payload

    async def process_message(self, payload: Any) -> None:
        """
        使用行锁追加会话消息并提交事务
        :param payload: 已校验的持久化任务字典
        :type payload: Any
        :return: None
        :rtype: None
        """
        task: Dict[str, Any] = payload
        async with AsyncSessionLocal() as db:
            await ConversationRepository(db).append_message(
                task["session_id"],
                str(task["user_id"]),
                task["pair"],
            )
            await db.commit()
