#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_summary_task.py
# @Author: 测试
# @Date: 2026/7/30
# @Desc: 群日摘要定时任务入口单元测试 — 验证 daily_chat_summary 调度链路

from datetime import date
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scheduler.chat_summary.summary_task import daily_chat_summary


class TestDailyChatSummaryTask:
    """daily_chat_summary — 受控入口与调度链路"""

    async def test_invokes_reclaim_and_process_dates(self) -> None:
        """验证入口先回收过期 generating，再调用批处理"""
        fake_db = MagicMock()
        fake_db.__aenter__ = AsyncMock(return_value=fake_db)
        fake_db.__aexit__ = AsyncMock(return_value=None)
        fake_db.commit = AsyncMock()

        repo_mock = MagicMock()
        repo_mock.reclaim_stale_generating = AsyncMock(return_value=2)

        service_mock = MagicMock()
        service_mock.process_dates = AsyncMock(
            return_value={
                "scanned": 3,
                "succeeded": 1,
                "skipped": 0,
                "failed": 2,
            }
        )

        with (
            patch(
                "scheduler.chat_summary.summary_task.AsyncSessionLocal",
                return_value=fake_db,
            ),
            patch(
                "scheduler.chat_summary.summary_task.GroupDailyChatSummaryRepository",
                return_value=repo_mock,
            ),
            patch(
                "scheduler.chat_summary.summary_task.GroupDailyChatSummaryService",
                return_value=service_mock,
            ),
        ):
            await daily_chat_summary()

        repo_mock.reclaim_stale_generating.assert_awaited_once()
        service_mock.process_dates.assert_awaited_once()
        # 传入日期长度应为 7（最近七天）
        arg_dates: list = service_mock.process_dates.call_args.args[0]
        assert len(arg_dates) == 7
        assert all(isinstance(item, date) for item in arg_dates)

    async def test_no_commit_when_nothing_reclaimed(self) -> None:
        """回收数量为 0 时不调用 db.commit"""
        fake_db = MagicMock()
        fake_db.__aenter__ = AsyncMock(return_value=fake_db)
        fake_db.__aexit__ = AsyncMock(return_value=None)
        fake_db.commit = AsyncMock()

        repo_mock = MagicMock()
        repo_mock.reclaim_stale_generating = AsyncMock(return_value=0)

        service_mock = MagicMock()
        service_mock.process_dates = AsyncMock(
            return_value={
                "scanned": 0,
                "succeeded": 0,
                "skipped": 0,
                "failed": 0,
            }
        )

        with (
            patch(
                "scheduler.chat_summary.summary_task.AsyncSessionLocal",
                return_value=fake_db,
            ),
            patch(
                "scheduler.chat_summary.summary_task.GroupDailyChatSummaryRepository",
                return_value=repo_mock,
            ),
            patch(
                "scheduler.chat_summary.summary_task.GroupDailyChatSummaryService",
                return_value=service_mock,
            ),
        ):
            await daily_chat_summary()

        fake_db.commit.assert_not_awaited()
