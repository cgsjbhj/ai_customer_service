#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据 ORM — roomid/群名 + 负责人快照（负责人直接挂群上）

from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Room(Base):
    """
    群主数据。

    存储企微群 ID、群名，以及该群的负责人（员工）快照。
    负责人挂群上（非独立绑定表）：聊天分析报告对该群只统计负责人的回复时效。

    :ivar roomid: 企微群聊 ID（唯一）
    :ivar room_name: 群名
    :ivar owner_staff_id: 负责人员工 ID（外键 → staffs.id，ON DELETE SET NULL）
    :ivar owner_wx_user_id: 负责人企微 userid 快照（便于报告配对直接读，免 JOIN）
    :ivar owner_name: 负责人姓名快照
    :ivar is_active: 是否启用
    """

    __tablename__ = "rooms"

    roomid: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, comment="企微群聊 ID（唯一）")
    room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="群名")
    owner_staff_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("staffs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="负责人员工 ID",
    )
    owner_wx_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人企微 userid 快照")
    owner_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人姓名快照")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")

    def __repr__(self) -> str:
        return f"<Room(id={self.id}, roomid={self.roomid}, owner={self.owner_name})>"
