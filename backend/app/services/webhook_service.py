#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_service.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消息处理服务 — 会话映射、用户匹配、图片两段合并、任务构造与发布
import json
import uuid
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis_client
from app.models.wecom_user import WecomExternalUser
from app.schemas.webhook import WebhookRequest, WebhookTaskPayload
from utils.constants import WEBHOOK_TASK_STREAM
from utils.logger_setup import logger
from utils.producer import RedisStreamProducer

_SESSION_KEY = "webhook:session:{conversation_id}"
_IMAGE_CACHE_KEY = "webhook:image:{message_id}"
_SESSION_TTL = 90
_IMAGE_CACHE_TTL = 600


class WebhookService:
    """Webhook 消息处理编排。"""

    def __init__(self, db: AsyncSession) -> None:
        """
        初始化服务
        :param db: 数据库会话
        :type db: AsyncSession
        :return: None
        :rtype: None
        """
        self.db = db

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
        logger.info("新建 webhook 会话映射: conversation_id={}, session_id={}".format(conversation_id, session_id))
        return session_id

    async def match_user(self, sender_name: str) -> Dict[str, Any]:
        """
        按 senderName 匹配 wecom_external_users 表
        :param sender_name: 发送者名称
        :type sender_name: str
        :return: {"user_id": int, "sender_name": str}
        :rtype: Dict[str, Any]
        """
        if not sender_name:
            return {"user_id": 0, "sender_name": ""}

        stmt = select(WecomExternalUser).where(
            WecomExternalUser.name == sender_name,
            WecomExternalUser.is_deleted == 0,
        )
        result = await self.db.execute(stmt)
        user = result.scalar_one_or_none()
        if user:
            return {"user_id": user.id, "sender_name": sender_name}

        logger.warning("webhook 用户匹配失败: sender_name={}".format(sender_name))
        return {"user_id": 0, "sender_name": sender_name}

    async def handle_image_merge(self, request: WebhookRequest) -> Optional[WebhookRequest]:
        """
        图片两段合并：chat.message 缓存到 Redis，message.image 到达时合并
        :param request: webhook 请求
        :type request: WebhookRequest
        :return: 合并后完整请求；第一阶段返回 None
        :rtype: Optional[WebhookRequest]
        """
        redis_client = await get_redis_client()
        key = _IMAGE_CACHE_KEY.format(message_id=request.messageId)

        if request.type == "message.image":
            cached = await redis_client.get(key)
            if cached:
                cached_data = json.loads(cached)
                merged = request.model_copy(update={"content": cached_data.get("content", ""), "contentType": 7})
                await redis_client.set(key, "", ex=1)
                logger.info("webhook 图片两段合并完成: message_id={}".format(request.messageId))
                return merged
            return None

        if request.pic:
            request_data = {
                "content": request.content,
                "senderName": request.senderName,
            }
            await redis_client.set(key, json.dumps(request_data, ensure_ascii=False), ex=_IMAGE_CACHE_TTL)
            logger.info("webhook 图片第一阶段缓存: message_id={}".format(request.messageId))

        return request

    async def publish_task(
        self,
        session_id: str,
        agent_id: str,
        robot_key: str,
        send_source: int,
        request: WebhookRequest,
        user_id: int,
    ) -> None:
        """
        构造 webhook 任务载荷并发布到 webhook_task_stream
        :param session_id: 会话 ID
        :type session_id: str
        :param agent_id: Agent 标识
        :type agent_id: str
        :param robot_key: 外部系统 robotKey
        :type robot_key: str
        :param send_source: 发送源
        :type send_source: int
        :param request: webhook 请求
        :type request: WebhookRequest
        :param user_id: 用户 ID
        :type user_id: int
        :return: None
        :rtype: None
        """
        payload = WebhookTaskPayload(
            session_id=session_id,
            agent_id=agent_id,
            robot_key=robot_key,
            send_source=send_source,
            conversation_id=request.conversationId,
            content=request.content,
            user_id=user_id,
            sender_name=request.senderName,
            msg_type=request.contentType,
            pic=request.pic,
            message_id=request.messageId,
            is_group_chat=request.isGroupChat,
        )
        producer = RedisStreamProducer(stream=WEBHOOK_TASK_STREAM)
        await producer.publish_json(payload.model_dump(), stream=WEBHOOK_TASK_STREAM)
        logger.info(
            "webhook 任务已发布: session_id={}, agent_id={}, robot_key={}".format(session_id, agent_id, robot_key)
        )
