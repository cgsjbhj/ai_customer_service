#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_event.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时事件 ORM — 按人提醒落库留痕（触发人/规则/回复状态），记录页与指标数据源
#        （spec: reply-timeout-rules「超时事件记录」）

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReplyTimeoutEvent(Base):
    """
    超时提醒事件 — 某负责人在某群被提醒一次的留痕。

    提醒成功即落 pending_reply；该回合随后被有效回复闭合时回填 replied + 回复时间。

    :ivar roomid: 群 ID
    :ivar room_name: 群名（提醒时快照）
    :ivar first_msgid: 回合首条客户消息 msgid
    :ivar first_at: 首条客户消息毫秒时间戳
    :ivar excerpt: 问题摘要
    :ivar staff_wx_id: 被提醒负责人 wx
    :ivar staff_name: 负责人姓名（提醒时快照）
    :ivar rule_name: 命中规则名（"默认"=全局档）
    :ivar threshold_seconds: 生效阈值秒
    :ivar reminded_at: 提醒时间
    :ivar status: pending_reply / replied
    :ivar replied_at: 回复时间（回填）
    """

    __tablename__ = "reply_timeout_events"

    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")
    room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="群名快照")
    first_msgid: Mapped[str] = mapped_column(String(128), nullable=False, comment="回合首条消息 msgid")
    first_at: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="首条客户消息毫秒时间戳")
    excerpt: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="问题摘要")
    staff_wx_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="被提醒负责人 wx")
    staff_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人姓名快照")
    rule_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="命中规则名")
    threshold_seconds: Mapped[int] = mapped_column(Integer, nullable=False, comment="生效阈值秒")
    reminded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="提醒时间")
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="pending_reply/replied")
    replied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, comment="回复时间")

    def __repr__(self) -> str:
        return (
            f"<ReplyTimeoutEvent(room={self.roomid}, staff={self.staff_wx_id}, rule={self.rule_name}, {self.status})>"
        )
