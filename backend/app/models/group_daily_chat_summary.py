#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: group_daily_chat_summary.py
# @Author: 万思磊
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要持久化模型

from datetime import date, datetime
from typing import Any, Dict, Optional

from sqlalchemy import Date, DateTime, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GroupDailyChatSummary(Base):
    """按群和采集日期保存可追溯的运营摘要。"""

    __tablename__ = "group_daily_chat_summaries"
    __table_args__ = (UniqueConstraint("collect_date", "roomid", name="uq_group_daily_chat_summary_date_room"),)

    collect_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="采集日期")
    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")
    room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="群名称快照")
    source_message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="源消息数")
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, comment="源消息 SHA-256 指纹")
    summary_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True, comment="结构化摘要")
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, index=True, comment="摘要状态")
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="当前指纹失败次数")
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="安全失败原因")
    model_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="实际模型名称")
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1", comment="提示词版本")
    generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, comment="生成时间")
