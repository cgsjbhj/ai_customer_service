#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registration_code.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 注册码模型, quantity 表示剩余可用次数

from enum import IntEnum

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RegistrationCodeStatus(IntEnum):
    """注册码状态"""

    ACTIVE = 0  # 可用 (quantity > 0)
    EXHAUSTED = 1  # 已耗尽 (quantity = 0)


class RegistrationCode(Base):
    """
    注册码模型
    :ivar id: 主键 (继承自 Base)
    :ivar code: 注册码字符串 (唯一)
    :ivar quantity: 剩余可用次数
    :ivar status: 状态 (0=可用, 1=已耗尽)
    """

    __tablename__ = "registration_codes"

    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="注册码")
    quantity: Mapped[int] = mapped_column(default=0, nullable=False, comment="剩余可用次数")
    status: Mapped[int] = mapped_column(
        default=RegistrationCodeStatus.ACTIVE,
        nullable=False,
        index=True,
        comment="状态: 0=可用, 1=已耗尽",
    )

    def __repr__(self) -> str:
        return f"<RegistrationCode id={self.id} code={self.code!r} qty={self.quantity}>"
