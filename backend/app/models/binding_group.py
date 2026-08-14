#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_group.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组聚合根 ORM — 若干员工共同负责若干群的某个时段；配对口径的权威来源

from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class BindingGroup(Base):
    """
    绑定组 — 「几个人共同负责几个群的某个时段」的权威聚合根。

    单人单群 = 含 1 群 1 人的绑定组；多人多群 = 多成员多群。
    负责模式由命中的成员并集人数派生（1=exclusive，≥2=shared），
    ``mode='auto'`` 时按派生，显式 ``exclusive``/``shared`` 时以显式为准。

    :ivar name: 绑定组名称
    :ivar time_slot: 值班时段 day / evening / night / all
    :ivar mode: 负责模式 auto(派生) / exclusive / shared
    :ivar is_active: 启停
    """

    __tablename__ = "binding_groups"
    __table_args__ = (
        # 同名活跃组唯一（软删行不受限, 便于隐式组复用）: 防并发/重复导入造出重名导致 _get_by_name 多行
        Index(
            "uq_binding_groups_active_name",
            "name",
            unique=True,
            postgresql_where=text("is_deleted = 0"),
        ),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="绑定组名称")
    time_slot: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="all",
        comment="值班时段 day/evening/night/all",
    )
    mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="auto",
        comment="负责模式 auto/exclusive/shared",
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")

    def __repr__(self) -> str:
        return f"<BindingGroup(id={self.id}, name={self.name}, time_slot={self.time_slot})>"


class BindingGroupMember(Base):
    """
    绑定组成员 — 组内员工。

    :ivar binding_group_id: 所属绑定组 ID（外键 → binding_groups.id，ON DELETE CASCADE）
    :ivar staff_id: 员工 ID（外键 → staffs.id，ON DELETE CASCADE）
    """

    __tablename__ = "binding_group_members"
    __table_args__ = (UniqueConstraint("binding_group_id", "staff_id", name="uq_binding_group_members_group_staff"),)

    binding_group_id: Mapped[int] = mapped_column(
        ForeignKey("binding_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属绑定组 ID",
    )
    staff_id: Mapped[int] = mapped_column(
        ForeignKey("staffs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="员工 ID",
    )

    def __repr__(self) -> str:
        return f"<BindingGroupMember(group={self.binding_group_id}, staff={self.staff_id})>"


class BindingGroupRoom(Base):
    """
    绑定组群 — 组内负责的群。

    :ivar binding_group_id: 所属绑定组 ID（外键 → binding_groups.id，ON DELETE CASCADE）
    :ivar roomid: 企微群聊 ID（不加外键，与 rooms.roomid 逻辑关联，便于群未注册时先绑定）
    """

    __tablename__ = "binding_group_rooms"
    __table_args__ = (UniqueConstraint("binding_group_id", "roomid", name="uq_binding_group_rooms_group_room"),)

    binding_group_id: Mapped[int] = mapped_column(
        ForeignKey("binding_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属绑定组 ID",
    )
    roomid: Mapped[str] = mapped_column(String(255), nullable=False, index=True, comment="企微群聊 ID")

    def __repr__(self) -> str:
        return f"<BindingGroupRoom(group={self.binding_group_id}, roomid={self.roomid})>"
