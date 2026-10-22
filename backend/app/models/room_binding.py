#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_binding.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 统一群绑定 ORM — 群 ↔ 员工/部门 单层绑定关系，配对口径的权威来源
#        （取代绑定组聚合模型：无组概念、无隐式组、无时段维度，绑定全天生效）


from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RoomBinding(Base):
    """
    统一群绑定 — 「某群由哪些员工/部门负责」的单层关系。

    每行一个绑定目标：``target_type='staff'`` 时 ``target_id`` 为员工 ID，
    ``'department'`` 时为部门 ID（多态目标，逻辑关联不加外键，roomid 同 BindingGroupRoom
    先例不加外键以支持群未注册时先绑定）。群的有效回复人集合 = 全部绑定员工 +
    部门绑定展开的在职成员的 wx_user_id 并集；负责模式按并集派生
    （1 人=exclusive，≥2 人或含部门=shared）。

    :ivar roomid: 企微群聊 ID（与 rooms.roomid 逻辑关联）
    :ivar target_type: 绑定目标类型 staff / department
    :ivar target_id: 员工 ID 或部门 ID（按 target_type 解释）
    """

    __tablename__ = "room_bindings"
    __table_args__ = (UniqueConstraint("roomid", "target_type", "target_id", name="uq_room_bindings_room_target"),)

    TARGET_STAFF = "staff"
    TARGET_DEPARTMENT = "department"

    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")
    target_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="绑定目标类型 staff/department",
    )
    target_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
        comment="员工 ID 或部门 ID（按 target_type 解释）",
    )

    def __repr__(self) -> str:
        return f"<RoomBinding(roomid={self.roomid}, {self.target_type}:{self.target_id})>"
