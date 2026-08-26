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

    def test_removed_task_ids_contains_cleanup_file_records_id(self) -> None:
        """
        cleanup_pending_file_records 同样已从 _TASK_MODULES 注释停用，必须进入墓碑清单。
        :return: None
        :rtype: None
        """
        assert "cleanup_pending_file_records" in scheduler_module._REMOVED_TASK_IDS


class TestRegisterTasksPurgesRemovedIds:
    """register_tasks 直接清理 Redis store（asyncz:tasks hash 与 asyncz:run_times zset）中墓碑 id 的残留。

    背景：asyncz 在 scheduler.start() 前调用 scheduler.delete_task 只搜本进程 pending 列表、
    够不到 store，旧实现（mock 单测）实际从未清理 Redis 残留，停用任务仍按 store 定义触发。
    """

    @staticmethod
    def _spec(task_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            id=task_id,
            name=task_id,
            trigger="cron",
            trigger_args={},
        )

    def test_purges_removed_ids_from_tasks_hash_and_run_times_zset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        register_tasks 对全部墓碑 id 执行 HDEL asyncz:tasks 与 ZREM asyncz:run_times，再注册现有任务。
        :return: None
        :rtype: None
        """
        fake_redis = MagicMock()
        monkeypatch.setattr(scheduler_module.sync_redis, "from_url", lambda url: fake_redis)
        fake_scheduler = MagicMock()
        monkeypatch.setattr(
            scheduler_module,
            "all_tasks",
            lambda: [self._spec("daily_chat_analysis_report")],
        )

        scheduler_module.register_tasks(fake_scheduler, redis_url="redis://fake:6379/1")

        hdel_calls = [call.args for call in fake_redis.hdel.call_args_list]
        zrem_calls = [call.args for call in fake_redis.zrem.call_args_list]
        assert ("asyncz:tasks",) + scheduler_module._REMOVED_TASK_IDS in hdel_calls
        assert ("asyncz:run_times",) + scheduler_module._REMOVED_TASK_IDS in zrem_calls
        added_ids = [call.kwargs["id"] for call in fake_scheduler.add_task.call_args_list]
        assert added_ids == ["daily_chat_analysis_report"]

    def test_no_residual_returns_zero_without_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        残留不存在时 HDEL/ZREM 返回 0，不抛异常、不影响注册流程。
        :return: None
        :rtype: None
        """
        fake_redis = MagicMock()
        fake_redis.hdel.return_value = 0
        fake_redis.zrem.return_value = 0
        monkeypatch.setattr(scheduler_module.sync_redis, "from_url", lambda url: fake_redis)
        fake_scheduler = MagicMock()
        monkeypatch.setattr(scheduler_module, "all_tasks", lambda: [])

        scheduler_module.register_tasks(fake_scheduler, redis_url="redis://fake:6379/1")

        assert fake_scheduler.add_task.call_count == 0
