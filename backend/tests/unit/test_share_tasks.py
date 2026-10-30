#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_share_tasks.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 报告分享定时任务单测 — 08:30 推送（开关/无报告/多时段汇总）+ 过期清理（全 mock，不落库）

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from scheduler.chat_analysis.share_cleanup_task import daily_chat_report_share_cleanup
from scheduler.chat_analysis.share_push_task import daily_chat_report_share_push
from scheduler.runner import TaskContext

_PUSH_MOD = "scheduler.chat_analysis.share_push_task"
_CLEAN_MOD = "scheduler.chat_analysis.share_cleanup_task"


def _ctx():
    db = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return TaskContext(db=db), db


class TestSharePushTask:
    """每日 08:30 报告分享链接推送任务分支覆盖（推送出口 = push_report_markdown, 开关 = 动态配置）。"""

    @staticmethod
    def _config_cls(enabled: bool) -> MagicMock:
        svc = MagicMock()
        svc.get_report_push_config = AsyncMock(return_value=SimpleNamespace(enabled=enabled, receivers=[]))
        return MagicMock(return_value=svc)

    async def test_flag_off_skips(self) -> None:
        """推送开关关闭：不查报告、不签发、不推送。"""
        ctx, _ = _ctx()
        with patch.multiple(_PUSH_MOD, SystemConfigService=self._config_cls(False)):
            await daily_chat_report_share_push(ctx)  # 其余路径不触发即通过

    async def test_no_reports_skips(self) -> None:
        """前一日无成功报告：跳过推送。"""
        ctx, _ = _ctx()
        repo = MagicMock()
        repo.list_succeeded_by_date = AsyncMock(return_value=[])
        push = AsyncMock()
        with patch.multiple(
            _PUSH_MOD,
            SystemConfigService=self._config_cls(True),
            ChatAnalysisReportRepository=MagicMock(return_value=repo),
            push_report_markdown=push,
        ):
            await daily_chat_report_share_push(ctx)
        push.assert_not_awaited()

    async def test_multi_slots_aggregated_into_one_message(self) -> None:
        """多时段报告：逐时段签发，汇总为一条企微消息。"""
        ctx, _ = _ctx()
        reports = [
            SimpleNamespace(time_slot="day"),
            SimpleNamespace(time_slot="evening"),
        ]
        repo = MagicMock()
        repo.list_succeeded_by_date = AsyncMock(return_value=reports)
        service = MagicMock()
        service.create_or_reuse = AsyncMock(
            side_effect=[
                ("https://cos/day.html", False),
                ("https://cos/eve.html", True),
            ]
        )
        push = AsyncMock(return_value=True)
        with patch.multiple(
            _PUSH_MOD,
            SystemConfigService=self._config_cls(True),
            ChatAnalysisReportRepository=MagicMock(return_value=repo),
            ChatReportShareService=MagicMock(return_value=service),
            push_report_markdown=push,
        ):
            await daily_chat_report_share_push(ctx)

        assert service.create_or_reuse.await_count == 2
        push.assert_awaited_once()
        content = push.await_args.args[1]
        assert "https://cos/day.html" in content
        assert "https://cos/eve.html" in content

    async def test_single_slot_failure_does_not_break_others(self) -> None:
        """单时段签发失败：rollback 该条，其余时段照常汇总推送。"""
        ctx, db = _ctx()
        reports = [
            SimpleNamespace(time_slot="day"),
            SimpleNamespace(time_slot="evening"),
        ]
        repo = MagicMock()
        repo.list_succeeded_by_date = AsyncMock(return_value=reports)
        service = MagicMock()
        service.create_or_reuse = AsyncMock(side_effect=[RuntimeError("cos down"), ("https://cos/eve.html", False)])
        push = AsyncMock(return_value=True)
        with patch.multiple(
            _PUSH_MOD,
            SystemConfigService=self._config_cls(True),
            ChatAnalysisReportRepository=MagicMock(return_value=repo),
            ChatReportShareService=MagicMock(return_value=service),
            push_report_markdown=push,
        ):
            await daily_chat_report_share_push(ctx)

        db.rollback.assert_awaited_once()
        push.assert_awaited_once()
        content = push.await_args.args[1]
        assert "https://cos/eve.html" in content
        assert "https://cos/day.html" not in content

    async def test_all_slots_fail_no_push(self) -> None:
        """全部时段签发失败：不推送。"""
        ctx, _ = _ctx()
        repo = MagicMock()
        repo.list_succeeded_by_date = AsyncMock(return_value=[SimpleNamespace(time_slot="day")])
        service = MagicMock()
        service.create_or_reuse = AsyncMock(side_effect=RuntimeError("cos down"))
        push = AsyncMock()
        with patch.multiple(
            _PUSH_MOD,
            SystemConfigService=self._config_cls(True),
            ChatAnalysisReportRepository=MagicMock(return_value=repo),
            ChatReportShareService=MagicMock(return_value=service),
            push_report_markdown=push,
        ):
            await daily_chat_report_share_push(ctx)
        push.assert_not_awaited()


class TestShareCleanupTask:
    """报告分享过期清理任务分支覆盖。"""

    def _build(self, record_ids, cleanup_side_effect=None):
        ctx, db = _ctx()
        records = [SimpleNamespace(id=i) for i in record_ids]
        repo = MagicMock()
        repo.list_expired_by_business_module = AsyncMock(return_value=records)
        repo.decrement_ref_returning = AsyncMock(return_value=0)
        cleanup = AsyncMock(side_effect=cleanup_side_effect or [True] * len(record_ids))
        settings_mock = SimpleNamespace(REPORT_SHARE_TOKEN_TTL_DAYS=30)
        patcher = patch.multiple(
            _CLEAN_MOD,
            settings=settings_mock,
            FileRecordRepository=MagicMock(return_value=repo),
            cleanup_if_zero=cleanup,
        )
        return patcher, ctx, db, repo, cleanup

    async def test_expired_records_cleaned(self) -> None:
        """到期记录：逐条递减（事务内 commit）→ 事务外 cleanup_if_zero。"""
        patcher, ctx, db, repo, cleanup = self._build([11, 12])
        with patcher:
            await daily_chat_report_share_cleanup(ctx)

        assert [c.args[0] for c in repo.decrement_ref_returning.await_args_list] == [
            11,
            12,
        ]
        assert db.commit.await_count == 2
        assert [c.args[1] for c in cleanup.await_args_list] == [11, 12]
        # 阈值 aware 且模块名正确
        args = repo.list_expired_by_business_module.await_args.args
        assert args[0] == "chat-analysis-report"
        assert args[1].tzinfo is not None

    async def test_not_expired_untouched(self) -> None:
        """无到期记录：不递减、不清理。"""
        patcher, ctx, db, repo, cleanup = self._build([])
        with patcher:
            await daily_chat_report_share_cleanup(ctx)
        repo.decrement_ref_returning.assert_not_awaited()
        cleanup.assert_not_awaited()

    async def test_single_failure_does_not_interrupt(self) -> None:
        """单条失败 rollback 不中断后续记录。"""
        patcher, ctx, db, repo, cleanup = self._build([21, 22], cleanup_side_effect=[Exception("boom"), True])
        with patcher:
            await daily_chat_report_share_cleanup(ctx)

        assert [c.args[1] for c in cleanup.await_args_list] == [21, 22]
        db.rollback.assert_awaited_once()
