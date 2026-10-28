#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_system_config_service.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 动态配置服务单测 — 默认回落 / 写读往返 / 值域校验 / 软删行复活复用 key
#        （spec: system-config「动态配置存取」「超时配置项」）

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.system_config import SystemConfig
from app.repositories.system_config import SystemConfigRepository
from app.services.system_config_service import (
    DEFAULT_ENABLED,
    DEFAULT_THRESHOLD_SECONDS,
    KEY_ENABLED,
    KEY_THRESHOLD,
    SystemConfigService,
)


class TestSystemConfigService:
    """SystemConfigService：默认回落 / 写读 / 校验 / 复活。"""

    async def test_unconfigured_falls_back_to_defaults(self, db_session: AsyncSession) -> None:
        """未写入过的键: 回落代码内置默认（开关关, 阈值 900）。"""
        config = await SystemConfigService(db_session).get_reply_timeout_config()

        assert config.enabled is DEFAULT_ENABLED
        assert config.threshold_seconds == DEFAULT_THRESHOLD_SECONDS

    async def test_save_then_read_roundtrip(self, db_session: AsyncSession) -> None:
        """保存开关与阈值后读回生效值, 变更人落库。"""
        service = SystemConfigService(db_session)

        await service.save_reply_timeout(enabled=True, threshold_seconds=600, updated_by="admin")
        config = await service.get_reply_timeout_config()

        assert config.enabled is True
        assert config.threshold_seconds == 600
        row = await SystemConfigRepository(db_session).get_raw(KEY_ENABLED)
        assert row is not None and row.updated_by == "admin"

    async def test_invalid_threshold_rejected(self, db_session: AsyncSession) -> None:
        """阈值 0 / 负数 / 超上限: 业务异常, 原值不变。"""
        service = SystemConfigService(db_session)
        await service.save_reply_timeout(enabled=False, threshold_seconds=900)

        for bad in (0, -60, 3601):
            with pytest.raises(AppException):
                await service.save_reply_timeout(enabled=False, threshold_seconds=bad)

        config = await service.get_reply_timeout_config()
        assert config.threshold_seconds == 900

    async def test_non_bool_enabled_rejected(self, db_session: AsyncSession) -> None:
        """开关非布尔: 业务异常。"""
        with pytest.raises(AppException):
            # noqa 提示: 故意传非布尔
            await SystemConfigService(db_session).save_reply_timeout(enabled="on", threshold_seconds=900)  # type: ignore[arg-type]

    async def test_corrupt_value_falls_back_to_default(self, db_session: AsyncSession) -> None:
        """库内值损坏（非 JSON/类型漂移）: 读侧回落默认不报错。"""
        await SystemConfigRepository(db_session).upsert(KEY_THRESHOLD, 600)

        # 直接篡改为损坏 JSON 与越界值
        row = (
            (await db_session.execute(select(SystemConfig).where(SystemConfig.key == KEY_THRESHOLD))).scalars().first()
        )
        assert row is not None
        row.value = "{not-json"
        config = await SystemConfigService(db_session).get_reply_timeout_config()
        assert config.threshold_seconds == DEFAULT_THRESHOLD_SECONDS

        row.value = "99999"
        config = await SystemConfigService(db_session).get_reply_timeout_config()
        assert config.threshold_seconds == DEFAULT_THRESHOLD_SECONDS

    async def test_deleted_row_revived_on_reupsert(self, db_session: AsyncSession) -> None:
        """同名软删行: 再写时复活复用（不违反活跃键唯一索引）。"""
        repo = SystemConfigRepository(db_session)
        row = await repo.upsert(KEY_ENABLED, True)
        row.is_deleted = 1
        await db_session.flush()

        revived = await repo.upsert(KEY_ENABLED, False, updated_by="op")

        assert revived.id == row.id
        assert revived.is_deleted == 0
        assert await repo.get_value(KEY_ENABLED) is False
