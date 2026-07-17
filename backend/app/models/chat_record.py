#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_record.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 企微群聊聊天记录 — 按"天 + 群 id"维度存储

from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ChatRecordDay(Base):
    """
    群聊聊天记录 — 按天+群维度存储
    每天每个群一行，消息存为 JSON 数组

    :ivar collect_date: 采集日期（消息归属的日历日期）
    :ivar roomid: 企微群聊 ID
    :ivar room_name: 群名称（从外部群管理 API 获取）
    :ivar message_count: 该群该天的消息总数
    :ivar messages_json: 消息数组，每项含 msgid/from_user/msgtype/content/sdkfileid/msgtime
    """

    __tablename__ = "chat_record_days"
    __table_args__ = (UniqueConstraint("collect_date", "roomid", name="uq_chat_record_date_room"),)

    collect_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="采集日期")
    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")
    room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="群名称")
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="消息数")
    messages_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False, comment="消息数组")
