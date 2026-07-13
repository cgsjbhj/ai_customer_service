#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: role.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 角色模型 Role

from typing import Optional

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Role(Base):
    """
    角色模型
    :ivar id: 主键 (继承自 Base)
    :ivar name: 角色名称
    :ivar code: 角色编码 (唯一, 用于业务识别, 如 admin/operator)
    :ivar description: 角色描述 (可空)
    :ivar is_admin: 是否管理员角色 (全局唯一, 唯一性由应用层保障, 不设数据库唯一约束)
    """

    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="角色名称")
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="角色编码")
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="角色描述")
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否管理员角色")

    def __repr__(self) -> str:
        return f"<Role id={self.id} code={self.code!r}>"
