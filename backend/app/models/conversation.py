#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversation.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 对话 ORM 模型 (消息以 JSON 字段压缩存储, 一个会话一行数据)

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Conversation(Base):
    """
    对话/会话表 (消息以 JSON 字段压缩存储)
    :ivar session_id: 前端生成的 UUID v4 字符串, 业务唯一标识
    :ivar user_id: 会话归属 ID 字符串 (webhook=外部会话 ID 原值如 R:10742606173158961; JWT=str(users.id))
    :ivar agent_id: 使用的 Agent 标识 (扩展预留)
    :ivar title: 会话标题
    :ivar messages_json: JSON 消息列表, 结构见 schemas/conversation.py 的 MessagePair
    """

    __tablename__ = "conversations"

    session_id: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
        index=True,
        comment="前端生成的 UUID v4",
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="会话归属 ID 字符串 (webhook=外部会话 ID 原值 / JWT=str(users.id))",
    )
    agent_id: Mapped[str] = mapped_column(
        String(64),
        default="",
        nullable=False,
        index=True,
        comment="使用的 Agent 标识",
    )
    client: Mapped[str] = mapped_column(
        String(64),
        default="",
        nullable=False,
        comment="平台级来源标识 (如 yjy_wework), 区别于 send_source 发送通道",
    )
    title: Mapped[str] = mapped_column(
        String(255),
        default="新对话",
        nullable=False,
        comment="会话标题",
    )
    messages_json: Mapped[dict] = mapped_column(
        JSON,
        default=list,
        nullable=False,
        comment="消息 JSON 数组, 每项含 question/question_at/answer/answer_at/duration_ms",
    )
