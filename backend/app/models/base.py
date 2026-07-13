#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: base.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: SQLAlchemy 声明基类与公共字段混入 (主键/时间戳)

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class IdMixin:
    """主键 id 混入"""

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)


class TimestampMixin:
    """创建/更新时间戳混入"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class BaseModelMixin(IdMixin, TimestampMixin):
    """统一模型混入: 主键 + 时间戳 + 逻辑删除"""

    is_deleted: Mapped[int] = mapped_column(
        default=0,
        nullable=False,
        comment="逻辑删除: 0=未删除, 1=已删除",
    )


class Base(DeclarativeBase, BaseModelMixin):
    """
    统一声明基类
    所有业务模型继承本类即可自动获得主键、时间戳与逻辑删除字段
    """
