#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 动态配置 ORM — 控制中心键值配置（运行期热生效，如超时提醒开关/阈值）

from typing import Optional

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SystemConfig(Base):
    """
    动态配置 — 键值型运行配置，控制中心读写。

    value 存 JSON 字符串（布尔/数值/对象统一编码），读侧按 key 解码并回落代码内置默认；
    同名活跃键唯一（软删行不受限, 便于复用 key 先例），变更记录 updated_by/updated_at。

    :ivar key: 配置键（如 reply_timeout.enabled）
    :ivar value: 配置值 JSON 字符串
    :ivar remark: 说明
    :ivar updated_by: 最后变更人（登录用户名）
    """

    __tablename__ = "system_configs"

    key: Mapped[str] = mapped_column(String(128), nullable=False, index=True, comment="配置键")
    value: Mapped[str] = mapped_column(Text, nullable=False, comment="配置值 JSON 字符串")
    remark: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="配置说明")
    updated_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="最后变更人")

    def __repr__(self) -> str:
        return f"<SystemConfig(key={self.key}, value={self.value[:32]})>"
