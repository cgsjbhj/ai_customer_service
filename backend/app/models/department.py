#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: department.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 部门主数据 ORM 模型 — 聊天分析报告按部门分组展示员工时效

from typing import Optional

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Department(Base):
    """
    部门主数据

    用于聊天分析报告中按部门分组展示员工时效分布。
    名称唯一；支持启停与逻辑删除。

    :ivar name: 部门名称（唯一）
    :ivar code: 部门代码（可选）
    :ivar sort_order: 展示排序，默认 0
    :ivar is_active: 启停状态，True=启用
    """

    __tablename__ = "departments"

    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="部门名称（唯一）")
    code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, comment="部门代码（可选）")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="展示排序")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")

    def __repr__(self) -> str:
        return f"<Department(id={self.id}, name={self.name}, is_active={self.is_active})>"
