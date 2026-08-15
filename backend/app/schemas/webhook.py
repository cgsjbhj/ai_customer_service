#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 匿名接入 Schema — 外部系统推送消息的请求体与任务载荷
from typing import Any, Dict

from app.schemas.common import CSTBaseModel


class WebhookRequest(CSTBaseModel):
    """外部系统 webhook 推送消息请求体。

    字段按有机云实际推送字段命名（驼峰），robotKey 用于区分接入源。
    """

    robotKey: str
    conversationId: str
    content: str = ""
    contentType: int = 1
    isGroupChat: bool = False
    type: str = ""
    pic: str = ""
    messageId: str = ""
    senderName: str = ""
    senderId: str = ""


class WebhookTaskPayload(CSTBaseModel):
    """Webhook 消费者任务载荷 (JSON，发布到 webhook_task_stream)。"""

    session_id: str
    agent_id: str
    robot_key: str
    send_source: int
    conversation_id: str
    content: str
    user_id: int = 0
    sender_name: str = ""
    msg_type: int = 1
    pic: str = ""
    message_id: str = ""
    is_group_chat: bool = False
    client: str = ""
    history: list = []
    webhook_extra: Dict[str, Any] = {}
