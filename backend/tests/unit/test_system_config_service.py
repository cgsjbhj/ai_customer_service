#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_system_config_service.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 动态配置服务单测 — 默认回落 / 写读往返 / 值域校验 / 软删行复活复用 key / 超时规则范围字段校验与归一
#        / 日报超时独立配置（回落/校验/归一/与提醒键互不影响）
#        （spec: system-config「动态配置存取」「超时配置项」, spec: reply-timeout-rules「范围字段保存校验」；
#        spec: chat-reply-timeout-metric「日报超时独立配置」）

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.staff import Staff
from app.models.system_config import SystemConfig
from app.repositories.system_config import SystemConfigRepository
from app.services.system_config_service import (
    DEFAULT_ENABLED,
    DEFAULT_THRESHOLD_SECONDS,
    KEY_ENABLED,
    KEY_REPORT_TIMEOUT_RULES,
    KEY_REPORT_TIMEOUT_THRESHOLD,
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
        assert words["custom"][-1]["word"] == "是"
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


class TestTimeoutRulesScopeSave:
    """超时规则范围字段保存（spec: reply-timeout-rules「范围字段保存校验」「规则范围绑定存储契约」）。"""

    async def test_scope_saved_and_normalized(self, db_session: AsyncSession) -> None:
        """范围字段合法保存：关键词与旧值合并去重, 回写 legacy 首关键词, owner 原样入库。"""
        db_session.add(Staff(wx_user_id="t_zhang", name="张三", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        rules, _ = await service.save_timeout_rules(
            [
                {
                    "name": "范围档",
                    "staff_wx_ids": ["t_zhang"],
                    "threshold_seconds": 300,
                    "room_keywords": ["央厨", "生鲜", "生鲜"],
                    "room_keyword": "门店",
                    "owner_wx_ids": ["t_zhang"],
                }
            ],
            [],
            updated_by="op",
        )

        assert rules[0]["room_keywords"] == ["央厨", "生鲜", "门店"]
        assert rules[0]["room_keyword"] == "央厨"  # legacy 首关键词回写（回滚兜底）
        assert rules[0]["owner_wx_ids"] == ["t_zhang"]
        stored_rules, _ = await service.get_timeout_rules()
        assert stored_rules[0]["room_keywords"] == ["央厨", "生鲜", "门店"]

    async def test_legacy_only_rule_normalized(self, db_session: AsyncSession) -> None:
        """旧格式规则（仅单值 room_keyword）保存后归一为多选格式。"""
        db_session.add(Staff(wx_user_id="t_li", name="李四", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        rules, _ = await service.save_timeout_rules(
            [{"name": "旧档", "staff_wx_ids": ["t_li"], "threshold_seconds": 300, "room_keyword": "央厨"}],
            [],
        )

        assert rules[0]["room_keywords"] == ["央厨"]
        assert rules[0]["room_keyword"] == "央厨"

    async def test_cleared_keywords_not_resurrected(self, db_session: AsyncSession) -> None:
        """清空关键词保存（无 legacy 字段）：存储为空列表 + 空 legacy, 不复活旧值。"""
        db_session.add(Staff(wx_user_id="t_wang", name="王五", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        rules, _ = await service.save_timeout_rules(
            [{"name": "全群档", "staff_wx_ids": ["t_wang"], "threshold_seconds": 300, "room_keywords": []}],
            [],
        )

        assert rules[0]["room_keywords"] == []
        assert rules[0]["room_keyword"] == ""

    async def test_owner_inactive_rejected_whole(self, db_session: AsyncSession) -> None:
        """群负责人离职/不存在：整体拒绝, 原配置不变。"""
        db_session.add(Staff(wx_user_id="t_ok", name="在职", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        with pytest.raises(AppException) as exc:
            await service.save_timeout_rules(
                [
                    {
                        "name": "幽灵负责人",
                        "staff_wx_ids": ["t_ok"],
                        "threshold_seconds": 300,
                        "owner_wx_ids": ["__ghost_owner__"],
                    }
                ],
                [],
            )
        assert "__ghost_owner__" in str(exc.value)

        rules, _ = await service.get_timeout_rules()
        assert rules == []

    async def test_invalid_keywords_rejected_whole(self, db_session: AsyncSession) -> None:
        """关键词条目空白/非字符串/集合结构非法：整体拒绝。"""
        db_session.add(Staff(wx_user_id="t_kw", name="关键词员工", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        base = {"name": "档", "staff_wx_ids": ["t_kw"], "threshold_seconds": 300}
        for bad_keywords in ([""], ["  "], [123], "央厨"):
            with pytest.raises(AppException):
                await service.save_timeout_rules([{**base, "room_keywords": bad_keywords}], [])

        with pytest.raises(AppException):
            await service.save_timeout_rules([{**base, "owner_wx_ids": "t_kw"}], [])

        rules, _ = await service.get_timeout_rules()
        assert rules == []


class TestReportTimeoutConfig:
    """日报超时独立配置（spec: chat-reply-timeout-metric「日报超时独立配置」）。

    回落 / 阈值校验 / 规则归一与 duty 拒绝 / 与提醒键互不影响。
    """

    async def test_unconfigured_falls_back_to_defaults(self, db_session: AsyncSession) -> None:
        """未写入过的键: 回落 900 阈值 + 空规则。"""
        config = await SystemConfigService(db_session).get_report_timeout_config()

        assert config.threshold_seconds == DEFAULT_THRESHOLD_SECONDS
        assert config.rules == []

    async def test_threshold_save_roundtrip_and_validation(self, db_session: AsyncSession) -> None:
        """阈值写读往返 + 越界整体拒绝原值不变 + 损坏值读侧回落。"""
        service = SystemConfigService(db_session)

        assert await service.save_report_timeout_threshold(600, updated_by="admin") == 600
        config = await service.get_report_timeout_config()
        assert config.threshold_seconds == 600

        for bad in (0, -60, 3601, "300"):  # type: ignore[misc]
            with pytest.raises(AppException):
                await service.save_report_timeout_threshold(bad)  # type: ignore[arg-type]
        assert (await service.get_report_timeout_config()).threshold_seconds == 600

        row = (
            (await db_session.execute(select(SystemConfig).where(SystemConfig.key == KEY_REPORT_TIMEOUT_THRESHOLD)))
            .scalars()
            .first()
        )
        assert row is not None
        row.value = "99999"  # 越界损坏值
        assert (await service.get_report_timeout_config()).threshold_seconds == DEFAULT_THRESHOLD_SECONDS

    async def test_rules_saved_normalized_and_notify_dropped(self, db_session: AsyncSession) -> None:
        """规则合法保存：范围归一（关键词合并去重 + legacy 回写）, notify 字段丢弃。"""
        db_session.add(Staff(wx_user_id="t_r1", name="日报员工", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        rules = await service.save_report_timeout_rules(
            [
                {
                    "name": "日报档",
                    "staff_wx_ids": ["t_r1"],
                    "threshold_seconds": 1800,
                    "room_keywords": ["央厨", "生鲜", "生鲜"],
                    "room_keyword": "门店",
                    "owner_wx_ids": ["t_r1"],
                    "schedule": {"weekdays": [1, 2, 3, 4, 5], "start": "09:00", "end": "18:30"},
                    "notify_wx_ids": ["t_r1"],  # 日报无通知语义, 保存时丢弃
                }
            ],
            updated_by="op",
        )

        assert rules[0]["room_keywords"] == ["央厨", "生鲜", "门店"]
        assert rules[0]["room_keyword"] == "央厨"
        assert "notify_wx_ids" not in rules[0]
        stored = await service.get_report_timeout_config()
        assert stored.rules[0]["room_keywords"] == ["央厨", "生鲜", "门店"]
        assert "notify_wx_ids" not in stored.rules[0]

    async def test_duty_rule_rejected(self, db_session: AsyncSession) -> None:
        """值班类型规则拒绝（提醒推送概念, 日报统计无意义）。"""
        db_session.add(Staff(wx_user_id="t_r2", name="值班员工", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        with pytest.raises(AppException) as exc:
            await service.save_report_timeout_rules(
                [{"type": "duty", "name": "夜班", "threshold_seconds": 300, "notify_wx_ids": ["t_r2"]}]
            )
        assert "值班" in str(exc.value)

        assert (await service.get_report_timeout_config()).rules == []

    async def test_inactive_staff_rejected_whole(self, db_session: AsyncSession) -> None:
        """非在职账号：整体拒绝, 原配置不变。"""
        db_session.add(Staff(wx_user_id="t_r3", name="在职员工", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        with pytest.raises(AppException):
            await service.save_report_timeout_rules(
                [{"name": "幽灵档", "staff_wx_ids": ["__ghost__"], "threshold_seconds": 300}]
            )
        assert (await service.get_report_timeout_config()).rules == []

    async def test_independent_from_reminder_keys(self, db_session: AsyncSession) -> None:
        """与提醒键互不影响：写提醒阈值/规则不改变日报读数, 反向亦然。"""
        db_session.add(Staff(wx_user_id="t_r4", name="独立员工", is_active=True))
        await db_session.flush()
        service = SystemConfigService(db_session)

        # 提醒侧写入 300 + 一条提醒规则
        await service.save_reply_timeout(enabled=True, threshold_seconds=300)
        await service.save_timeout_rules([{"name": "提醒档", "staff_wx_ids": ["t_r4"], "threshold_seconds": 300}], [])
        report = await service.get_report_timeout_config()
        assert report.threshold_seconds == DEFAULT_THRESHOLD_SECONDS  # 仍 900
        assert report.rules == []

        # 日报侧写入 1800 + 一条日报规则
        await service.save_report_timeout_threshold(1800)
        await service.save_report_timeout_rules(
            [{"name": "日报档", "staff_wx_ids": ["t_r4"], "threshold_seconds": 1800}]
        )
        reminder = await service.get_reply_timeout_config()
        assert reminder.threshold_seconds == 300  # 提醒读数不受影响
        reminder_rules, _ = await service.get_timeout_rules()
        assert len(reminder_rules) == 1 and reminder_rules[0]["threshold_seconds"] == 300

        # 键各自独立落库
        row = (
            (await db_session.execute(select(SystemConfig).where(SystemConfig.key == KEY_REPORT_TIMEOUT_THRESHOLD)))
            .scalars()
            .first()
        )
        assert row is not None and row.value == "1800"
        assert (await SystemConfigRepository(db_session).get_value(KEY_REPORT_TIMEOUT_RULES, []))[0]["name"] == "日报档"
        reminder_row = (
            (await db_session.execute(select(SystemConfig).where(SystemConfig.key == KEY_THRESHOLD))).scalars().first()
        )
        assert reminder_row is not None and reminder_row.value == "300"
