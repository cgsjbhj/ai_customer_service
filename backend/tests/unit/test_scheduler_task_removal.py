#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_scheduler_task_removal.py
# @Author: 金松
# @Date: 2026/8/18
# @Desc: 定时任务停用机制单元测试 — 验证 daily_chat_summary 从模块清单移除且 Redis store 残留被清理

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from asyncz.exceptions import TaskLookupError

from scheduler import scheduler as scheduler_module


class TestTaskModulesExcludesSummaryTask:
    """停用任务不再出现在模块注册清单。"""

    def test_summary_task_module_removed_from_task_modules(self) -> None:
        """
        scheduler.chat_summary.summary_task 已从 _TASK_MODULES 移除（停用每日群聊摘要定时任务）。
        :return: None
        :rtype: None
        """
        assert "scheduler.chat_summary.summary_task" not in scheduler_module._TASK_MODULES

    def test_removed_task_ids_contains_summary_task_id(self) -> None:
        """
        停用任务 id 进入墓碑清单，供 register_tasks 清理 Redis store 残留。
        :return: None
        :rtype: None
        """
        assert "daily_chat_summary" in scheduler_module._REMOVED_TASK_IDS


class TestRegisterTasksCleansRemovedIds:
    """register_tasks 注册前清理 _REMOVED_TASK_IDS 的 Redis store 残留定义。"""

    @staticmethod
    def _spec(task_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            id=task_id,
            name=task_id,
            trigger="cron",
            trigger_args={},
        )

    def test_removed_id_deleted_from_store(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        store 中存在 daily_chat_summary 残留记录时，register_tasks 会先 delete_task 清理再注册现有任务。
        :return: None
        :rtype: None
        """
        fake_scheduler = MagicMock()
        # 已注册任务只有一个，且不含停用任务
        monkeypatch.setattr(scheduler_module, "all_tasks", lambda: [self._spec("daily_chat_analysis_report")])

        scheduler_module.register_tasks(fake_scheduler)

        deleted_ids = [call.args[0] for call in fake_scheduler.delete_task.call_args_list]
        assert "daily_chat_summary" in deleted_ids
        assert "daily_chat_analysis_report" in deleted_ids
        added_ids = [call.kwargs["id"] for call in fake_scheduler.add_task.call_args_list]
        assert added_ids == ["daily_chat_analysis_report"]

    def test_missing_removed_id_is_silently_skipped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        残留 id 不存在（TaskLookupError）时静默跳过，不影响其他任务注册。
        :return: None
        :rtype: None
        """
        fake_scheduler = MagicMock()

        def delete_task(task_id: str) -> None:
            if task_id == "daily_chat_summary":
                raise TaskLookupError(task_id)
            return None

        fake_scheduler.delete_task.side_effect = delete_task
        monkeypatch.setattr(scheduler_module, "all_tasks", lambda: [])

        # 不抛异常即通过
        scheduler_module.register_tasks(fake_scheduler)
        assert fake_scheduler.add_task.call_count == 0
