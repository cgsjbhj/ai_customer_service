#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: user.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 用户模型 User, 通过 role_id 外键关联 Role

from typing import Optional

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.role import Role


class User(Base):
    """
    用户模型
    :ivar id: 主键 (继承自 Base)
    :ivar username: 用户名 (唯一)
    :ivar password_hash: 密码哈希 (bcrypt)
    :ivar email: 邮箱 (可空)
    :ivar is_active: 是否启用 (False 表示禁用, 登录会被拒绝)
    :ivar role_id: 角色 id (外键指向 roles.id, 可空)
    :ivar role: 关联角色 (selectin 预加载, 适配 async session)
    """

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="用户名")
    nickname: Mapped[str] = mapped_column(String(64), nullable=False, comment="昵称")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, comment="密码哈希")
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="邮箱")
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False, comment="是否启用")
    role_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="角色 id",
    )
    role: Mapped[Optional[Role]] = relationship(lazy="selectin")

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username!r}>"
