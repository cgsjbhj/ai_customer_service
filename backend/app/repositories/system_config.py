#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 动态配置仓储 — 活跃键读取与 upsert（软删行复活复用 key）

import json
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_config import SystemConfig
from app.repositories.base import BaseRepository


class SystemConfigRepository(BaseRepository[SystemConfig]):
    """动态配置 CRUD：值以 JSON 字符串落库，读侧解码。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=SystemConfig, db=db)

    async def get_raw(self, key: str) -> Optional[SystemConfig]:
        """
        取指定键的活跃配置行。

        :param key: 配置键
        :type key: str
        :return: 活跃配置行, 无则 None
        :rtype: Optional[SystemConfig]
        """
        rows = await self.db.execute(
            select(SystemConfig).where(SystemConfig.key == key, SystemConfig.is_deleted == 0).limit(1)
        )
        return rows.scalars().first()

    async def get_value(self, key: str, default: Any = None) -> Any:
        """
        取指定键的配置值（JSON 解码），无活跃行回落默认。

        :param key: 配置键
        :type key: str
        :param default: 未配置时的回落值
        :type default: Any
        :return: 解码后的配置值或默认值
        :rtype: Any
        """
        row = await self.get_raw(key)
        if row is None:
            return default
        try:
            return json.loads(row.value)
        except (TypeError, ValueError):
            return default

    async def upsert(self, key: str, value: Any, updated_by: Optional[str] = None) -> SystemConfig:
        """
        写入配置（活跃行更新值；软删同名行复活复用；否则插入）。

        :param key: 配置键
        :type key: str
        :param value: 配置值（JSON 编码落库）
        :type value: Any
        :param updated_by: 变更人（登录用户名）
        :type updated_by: Optional[str]
        :return: 写入后的配置行
        :rtype: SystemConfig
        """
        row = await self.get_raw(key)
        encoded = json.dumps(value, ensure_ascii=False)
        if row is not None:
            row.value = encoded
            row.updated_by = updated_by
            await self.db.flush()
            return row
        deleted_rows = await self.db.execute(
            select(SystemConfig).where(SystemConfig.key == key, SystemConfig.is_deleted == 1).limit(1)
        )
        deleted_row = deleted_rows.scalars().first()
        if deleted_row is not None:
            deleted_row.is_deleted = 0
            deleted_row.value = encoded
            deleted_row.updated_by = updated_by
            await self.db.flush()
            return deleted_row
        new_row = SystemConfig(key=key, value=encoded, updated_by=updated_by)
        self.db.add(new_row)
        await self.db.flush()
        return new_row
