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


class TestFilterPool:
    """过滤词池（spec: timeout-filter-pool）：勾选入池幂等 / 占位拒绝 / 词库全量 / 删除边界。"""

    async def test_append_list_remove_roundtrip(self, db_session: AsyncSession) -> None:
        """入池 → 词库可见（含 source）→ 幂等 → 删除 → 词库同步移除。"""
        service = SystemConfigService(db_session)

        added = await service.append_filter_word("是", updated_by="op")
        assert added == {"word": "是", "added": True}

        words = await service.list_filter_words()
        assert "是" == words["custom"][-1]["word"]
        assert words["custom"][-1]["mode"] == "exact"
        assert words["custom"][-1]["source"] == "timeout_record"
        assert "好的" in words["preset"]

        again = await service.append_filter_word("是", updated_by="op")
        assert again == {"word": "是", "added": False}

        removed = await service.remove_filter_word("是", updated_by="op")
        assert removed == {"word": "是", "removed": True}
        words = await service.list_filter_words()
        assert all(e.get("word") != "是" for e in words["custom"])

        again_rm = await service.remove_filter_word("是")
        assert again_rm == {"word": "是", "removed": False}

    async def test_preset_word_append_idempotent_and_remove_rejected(self, db_session: AsyncSession) -> None:
        """预置词条：入池幂等不进 custom；删除被拒绝。"""
        service = SystemConfigService(db_session)

        added = await service.append_filter_word("好的")
        assert added == {"word": "好的", "added": False}
        words = await service.list_filter_words()
        assert all(e.get("word") != "好的" for e in words["custom"])

        with pytest.raises(AppException):
            await service.remove_filter_word("好的")

    async def test_placeholder_and_empty_rejected(self, db_session: AsyncSession) -> None:
        """空内容与非文本占位（【图片】/[image]/【语音】）入池被拒。"""
        service = SystemConfigService(db_session)
        for bad in ("", "   ", "【图片】", "【语音】", "[image]", "【视频】"):
            with pytest.raises(AppException):
                await service.append_filter_word(bad)

    async def test_pooled_word_blocks_turn_open_via_whitelist(self, db_session: AsyncSession) -> None:
        """入池词条即时进入消费侧白名单口径（is_whitelisted 命中, 热生效）。"""
        from app.services.reply_timeout_rules import is_whitelisted

        service = SystemConfigService(db_session)
        await service.append_filter_word("是")
        _, whitelist = await service.get_timeout_rules()

        assert is_whitelisted("是", whitelist) is True
        assert is_whitelisted("是否发货", whitelist) is False  # exact 模式不误伤
