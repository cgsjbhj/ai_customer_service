#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_service.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 会话映射服务 — 仅保留 resolve_session (图片合并/任务发布/用户匹配已下沉至 webhook_pipeline)

import uuid

from app.core.redis import get_redis_client
from utils.logger_setup import logger

_SESSION_KEY = "webhook:session:{conversation_id}"
_SESSION_TTL = 90


class WebhookService:
    """Webhook 会话映射服务 (resolve_session, 在 pipeline 之外由 endpoint 调用)。"""

    async def resolve_session(self, conversation_id: str) -> str:
        """
        解析或创建 conversationId → session_id 映射 (Redis TTL=90s)

        :param conversation_id: 外部系统会话 ID
        :type conversation_id: str
        :return: 系统 session_id
        :rtype: str
        """
        redis_client = await get_redis_client()
        key = _SESSION_KEY.format(conversation_id=conversation_id)
        cached = await redis_client.get(key)
        if cached:
            await redis_client.set(key, cached, ex=_SESSION_TTL)
            return cached

        session_id = str(uuid.uuid4())
        await redis_client.set(key, session_id, ex=_SESSION_TTL)
        logger.info(f"新建 webhook 会话映射: conversation_id={conversation_id}, session_id={session_id}")
        return session_id
