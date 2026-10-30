#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_change_proposal.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定变更提案 ORM — 群名变更/每日比对检测到的绑定漂移，管理员审核后应用
#        （spec: binding-sync「每日检查与变更提案」「审核应用」）

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class BindingChangeProposal(Base):
    """
    绑定变更提案 — 「该群负责人应从 A 换为 B」的待审记录。

    同群至多一条 pending（迁移层部分唯一索引保证）；auto 档直改时落 approved(source=auto) 留痕。
    current/inferred 存 JSON 数组（wx_user_id 列表）。

    :ivar roomid: 群 ID
    :ivar old_room_name: 触发时旧群名（daily 源与 new 相同）
    :ivar new_room_name: 触发时新群名
    :ivar current_binding: 当前绑定 wx 列表 JSON
    :ivar inferred_binding: 推断绑定 wx 列表 JSON
    :ivar rule_desc: 命中规则描述（type:pattern）
    :ivar source: 触发源 rename/daily/auto
    :ivar status: pending/approved/rejected
    :ivar decided_by: 决策人（登录用户名）
    :ivar decided_at: 决策时间
    """

    __tablename__ = "binding_change_proposals"

    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")
    old_room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="旧群名")
    new_room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="新群名")
    current_binding: Mapped[str] = mapped_column(Text, nullable=False, comment="当前绑定 wx 列表 JSON")
    inferred_binding: Mapped[str] = mapped_column(Text, nullable=False, comment="推断绑定 wx 列表 JSON")
    rule_desc: Mapped[str] = mapped_column(String(64), nullable=False, comment="命中规则描述")
    source: Mapped[str] = mapped_column(String(16), nullable=False, comment="触发源 rename/daily/auto")
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="pending/approved/rejected")
    decided_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="决策人")
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, comment="决策时间")

    def __repr__(self) -> str:
        return f"<BindingChangeProposal(roomid={self.roomid}, status={self.status}, rule={self.rule_desc})>"
