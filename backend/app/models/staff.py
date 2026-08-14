#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 员工主数据 ORM 模型 — 通过 wx_user_id 关联聊天记录发言人，归属部门

from datetime import date
from typing import Optional

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Staff(Base):
    """
    员工主数据

    通过 ``wx_user_id`` 与 ``chat_record_days.messages_json.from_user`` 关联，
    归属到一个 :class:`Department`。离职员工保留历史报告数据但不再纳入新报告统计。

    :ivar wx_user_id: 企微 userid（唯一）
    :ivar name: 员工姓名
    :ivar department_id: 所属部门 ID（外键 → departments.id，ON DELETE RESTRICT）
    :ivar is_active: 是否在职
    :ivar employee_no: 工号（可选）
    :ivar joined_at: 入职日期（可选）
    :ivar remark: 备注（可选）
    """

    __tablename__ = "staffs"

    wx_user_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="企微 userid（唯一）")
    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="员工姓名")
    department_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="所属部门 ID",
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否在职")
    employee_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="工号（可选）")
    joined_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True, comment="入职日期（可选）")
    remark: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="备注（可选）")
    shift: Mapped[Optional[str]] = mapped_column(
        String(16),
        nullable=True,
        comment="班次展示标签 day/evening/both（仅展示，不参与配对判定）",
    )

    def __repr__(self) -> str:
        return f"<Staff(id={self.id}, wx_user_id={self.wx_user_id}, name={self.name})>"
