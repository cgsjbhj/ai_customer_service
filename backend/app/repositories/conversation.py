#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversation.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: 对话数据访问层 - 会话壳同步建立与行锁消息追加 (供 WS 第2条建壳 + persist 消费者第3条+追加)

from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.repositories.base import BaseRepository


class ConversationRepository(BaseRepository[Conversation]):
    """对话数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Conversation, db)

    async def create_with_messages(
        self,
        session_id: str,
        user_id: str,
        agent_id: str,
        title: str,
        messages: List[Dict[str, Any]],
    ) -> Conversation:
        """
        新建会话并写入初始消息 (WS 第2条消息时的会话壳同步建立)

        :param session_id: 会话 ID
        :type session_id: str
        :param user_id: 会话归属 ID 字符串 (JWT 模式=str(users.id))
        :type user_id: str
        :param agent_id: Agent 标识
        :type agent_id: str
        :param title: 会话标题
        :type title: str
        :param messages: 初始消息对列表 (含第1+2条)
        :type messages: List[Dict[str, Any]]
        :return: 新建的会话实例
        :rtype: Conversation
        """
        conv = Conversation(
            session_id=session_id,
            user_id=user_id,
            agent_id=agent_id,
            title=title,
            messages_json=messages,
        )
        return await self.add(conv)

    async def append_message(
        self,
        session_id: str,
        user_id: str,
        pair: Dict[str, Any],
    ) -> Optional[Conversation]:
        """
        行锁追加一条消息 (persist 消费者第3条+消息异步追加)

        SELECT ... FOR UPDATE 串行化并发追加, 防止多条 persist 任务并发消费同一会话时丢失更新。

        :param session_id: 会话 ID
        :type session_id: str
        :param user_id: 会话归属 ID 字符串 (JWT 模式=str(users.id))
        :type user_id: str
        :param pair: 待追加的消息对
        :type pair: Dict[str, Any]
        :return: 更新后的会话实例, 会话不存在返回 None
        :rtype: Optional[Conversation]
        """
        result = await self.db.execute(
            select(Conversation)
            .where(
                Conversation.session_id == session_id,
                Conversation.user_id == user_id,
                Conversation.is_deleted == 0,
            )
            .with_for_update()
        )
        conv = result.scalar_one_or_none()
        if conv is None:
            return None
        msgs: List[Dict[str, Any]] = list(conv.messages_json or [])
        msgs.append(pair)
        conv.messages_json = msgs
        await self.db.flush()
        return conv
