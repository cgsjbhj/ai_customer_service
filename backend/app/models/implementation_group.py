#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: implementation_group.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组 ORM — 组 = 员工集合（可跨部门、一人可属多组），用于实施/回访纪要的归属与分组展示

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ImplementationGroup(Base):
    """
    实施组 — 实施工程师编组，纪要按组归属、按组分块展示。

    与部门体系解耦：成员可跨部门，一名员工可同时属于多个实施组
    （其纪要在每个所在组的分块中各展示一份）。

    :ivar name: 实施组名称（活跃组内唯一）
    :ivar is_active: 启停
    """

    __tablename__ = "implementation_groups"
    __table_args__ = (
        # 同名活跃组唯一（软删行不受限），仿 binding_groups
        Index(
            "uq_implementation_groups_active_name",
            "name",
            unique=True,
            postgresql_where=text("is_deleted = 0"),
        ),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="实施组名称")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")

    def __repr__(self) -> str:
        return f"<ImplementationGroup(id={self.id}, name={self.name})>"


class ImplementationGroupMember(Base):
    """
    实施组成员 — 组内员工（多对多）。

    :ivar implementation_group_id: 所属实施组 ID（外键 → implementation_groups.id，ON DELETE CASCADE）
    :ivar staff_id: 员工 ID（外键 → staffs.id，ON DELETE CASCADE）
    """

    __tablename__ = "implementation_group_members"
    __table_args__ = (UniqueConstraint("implementation_group_id", "staff_id", name="uq_ig_members_group_staff"),)

    implementation_group_id: Mapped[int] = mapped_column(
        ForeignKey("implementation_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属实施组 ID",
    )
    staff_id: Mapped[int] = mapped_column(
        ForeignKey("staffs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="员工 ID",
    )

    def __repr__(self) -> str:
        return f"<ImplementationGroupMember(group={self.implementation_group_id}, staff={self.staff_id})>"
