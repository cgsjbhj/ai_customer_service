#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_service.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 会话映射服务 — resolve_session (Lua 原子解析) + refresh_session_ttl (回复侧续期)

import uuid

from app.core.redis import get_redis_client
from utils.logger_setup import logger

_SESSION_KEY = "webhook:session:{conversation_id}"
_SESSION_TTL = 600
_SESSION_LUA = "webhook_session"


class WebhookService:
    """Webhook 会话映射服务 (resolve_session / refresh_session_ttl, 在 pipeline 之外由 endpoint/消费者调用)。"""

    async def resolve_session(self, conversation_id: str) -> str:
        """
        原子解析或创建 conversationId → session_id 映射 (Lua 脚本, TTL=600s)

        脚本内一次完成「命中续期返回既有值 / 未命中以候选 uuid 建映射」, 消除 GET→SET 两步竞态:
        过期复活旧 session_id、并发首条消息双 uuid 裂会话。

        :param conversation_id: 外部系统会话 ID
        :type conversation_id: str
        :return: 系统 session_id
        :rtype: str
        :raises RuntimeError: Lua 脚本执行失败 (fail-loud, 不降级为非原子解析)
        """
        redis_client = await get_redis_client()
        key = _SESSION_KEY.format(conversation_id=conversation_id)
        candidate = str(uuid.uuid4())
        result = await redis_client.execute_lua_script(_SESSION_LUA, key, _SESSION_TTL, candidate)
        if not isinstance(result, str) or not result:
            raise RuntimeError(f"webhook 会话映射 Lua 解析失败: conversation_id={conversation_id}")
        if result == candidate:
            logger.info(f"新建 webhook 会话映射: conversation_id={conversation_id}, session_id={result}")
        return result

    async def refresh_session_ttl(self, conversation_id: str) -> bool:
        """
        刷新会话映射 TTL (仅续期, 映射不存在时不重建)

        供消费者在回复回发完成后调用, 使 TTL 计时锚点后移到「最后一次回复」。

        :param conversation_id: 外部系统会话 ID
        :type conversation_id: str
        :return: 映射存在且续期成功返回 True, 映射已过期返回 False
        :rtype: bool
        """
        redis_client = await get_redis_client()
        key = _SESSION_KEY.format(conversation_id=conversation_id)
        return await redis_client.expire(key, _SESSION_TTL)
