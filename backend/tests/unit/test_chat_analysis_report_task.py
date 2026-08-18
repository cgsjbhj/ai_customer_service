#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_task.py
# @Author: 金松
# @Date: 2026/8/18
# @Desc: 聊天分析报告定时任务单元测试 — CHAT_ANALYSIS_LLM_ENABLED 开关到 skip_llm 的接线

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings
from scheduler.chat_analysis.report_task import daily_chat_analysis_report
from scheduler.runner import TaskContext


def _make_ctx() -> TaskContext:
    """构造带 mock db 的任务上下文。"""
    ctx = MagicMock(spec=TaskContext)
    ctx.db = AsyncMock()
    return ctx


class TestLlmEnabledSwitch:
    """CHAT_ANALYSIS_LLM_ENABLED 开关：False 时 process_date 以 skip_llm=True 运行。"""

    @staticmethod
    async def _run_with_settings(monkeypatch: pytest.MonkeyPatch, llm_enabled: bool) -> dict:
        """在指定开关取值下跑定时任务，捕获传给 process_date 的参数。"""
        monkeypatch.setattr(settings, "CHAT_ANALYSIS_LLM_ENABLED", llm_enabled)
        monkeypatch.setattr(
            "scheduler.chat_analysis.report_task.reclaim_stale_generating",
            AsyncMock(return_value=0),
        )
        service = MagicMock()
        service.process_date = AsyncMock(return_value={"day": "succeeded", "evening": "succeeded"})
        captured: dict = {}

        async def capture_process_date(report_date, **kwargs):  # type: ignore[no-untyped-def]
            captured.update(kwargs)
            return {"day": "succeeded", "evening": "succeeded"}

        service.process_date = AsyncMock(side_effect=capture_process_date)
        with patch(
            "scheduler.chat_analysis.report_task.ChatAnalysisReportService",
            return_value=service,
        ):
            await daily_chat_analysis_report(_make_ctx())
        return captured

    async def test_disabled_passes_skip_llm_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """开关关闭时 skip_llm=True 透传到 process_date。"""
        captured = await self._run_with_settings(monkeypatch, llm_enabled=False)
        assert captured.get("skip_llm") is True
        assert captured.get("clear_existing") is True

    async def test_enabled_passes_skip_llm_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """开关开启（默认）时 skip_llm=False，正常调用 LLM。"""
        captured = await self._run_with_settings(monkeypatch, llm_enabled=True)
        assert captured.get("skip_llm") is False
