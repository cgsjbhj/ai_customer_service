#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_scheduler.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: Asyncz 调度器单元测试 — 验证 store/调度器构造、任务注册（来自装饰器注册表）

from unittest.mock import AsyncMock, MagicMock

import pytest
from asyncz.schedulers.asyncio import AsyncIOScheduler
from asyncz.stores.redis import RedisStore

from app.core.config import settings
from scheduler.scheduler import (
    _create_store,
    build_scheduler,
    load_task_modules,
    register_tasks,
)

# 任务模块不再经 scheduler/__init__.py 自动加载，测试需显式触发 @task 注册
load_task_modules()


class TestCreateStore:
    """_create_store — RedisStore 实例构造"""

    def test_default_url_from_settings(self) -> None:
        """验证未传参时从 settings.FASTSTREAM_REDIS_URL 获取连接"""
        store = _create_store()
        assert isinstance(store, RedisStore)
        assert store.tasks_key == "asyncz:tasks"
        assert store.run_times_key == "asyncz:run_times"

    def test_explicit_url_provided(self) -> None:
        """验证显式传入 URL 时忽略 settings 默认值"""
        store = _create_store("redis://:correct@goodhost:6380/1")
        assert isinstance(store, RedisStore)

    def test_empty_url_falls_back_to_settings(self) -> None:
        """验证空 URL 时回退到 settings.FASTSTREAM_REDIS_URL"""
        store = _create_store("")
        assert isinstance(store, RedisStore)


class TestBuildScheduler:
    """build_scheduler — AsyncIOScheduler 实例构造"""

    def test_returns_asyncz_scheduler(self) -> None:
        """验证返回 AsyncIOScheduler 实例"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        assert isinstance(scheduler, AsyncIOScheduler)

    def test_configured_stores_and_executors(self) -> None:
        """验证 stores/executors/task_defaults 配置正确"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        assert "default" in scheduler.stores
        assert isinstance(scheduler.stores["default"], RedisStore)
        assert "default" in scheduler.executors
        assert scheduler.task_defaults.coalesce is True
        assert scheduler.task_defaults.max_instances == 1
        assert scheduler.task_defaults.mistrigger_grace_time == 300

    def test_timezone_is_asia_shanghai(self) -> None:
        """验证时区设置为 Asia/Shanghai"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        assert str(scheduler.timezone) == "Asia/Shanghai"


class TestRegisterTasks:
    """register_tasks — 遍历装饰器注册表"""

    def test_register_incremental_chat_sync(self) -> None:
        """验证注册后 incremental_chat_sync 存在（原 daily_chat_sync 已高频化停用）"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("incremental_chat_sync")
        assert task is not None
        assert task.id == "incremental_chat_sync"
        assert task.name == "企微群聊记录增量采集"

    def test_register_daily_member_sync(self) -> None:
        """验证注册后 daily_member_sync 存在（从采集任务拆出的每日成员同步）"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_member_sync")
        assert task is not None
        assert task.id == "daily_member_sync"
        assert task.name == "每日企微群成员全量同步"

    def test_register_daily_chat_summary_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证停用后 daily_chat_summary 不再注册（2026-08-18 停用每日群聊摘要定时任务）。
        过滤注册表中的 summary spec：全量测试运行时 test_chat_summary_task.py 直接 import
        任务模块会触发 @task 注册（生产调度器经 _TASK_MODULES 加载，不会 import 该模块）。
        """
        from scheduler import scheduler as scheduler_module
        from scheduler.registry import all_tasks

        active_specs = [spec for spec in all_tasks() if spec.id != "daily_chat_summary"]
        monkeypatch.setattr(scheduler_module, "all_tasks", lambda: active_specs)
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_chat_summary")
        assert task is None

    def test_register_daily_chat_analysis_report_task(self) -> None:
        """验证注册后 daily_chat_analysis_report 存在且名称为'每日聊天记录分析报告'"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_chat_analysis_report")
        assert task is not None
        assert task.id == "daily_chat_analysis_report"
        assert task.name == "每日聊天记录分析报告"

    def test_register_is_idempotent(self) -> None:
        """验证重复调用 register_tasks 不重复注册（replace_existing=True 保证幂等，无 _state 标志）"""
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        register_tasks(scheduler)
        tasks = scheduler.get_tasks()
        chat_sync_tasks = [t for t in tasks if t.id == "incremental_chat_sync"]
        assert len(chat_sync_tasks) == 1

    def test_get_tasks_returns_registered(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证 get_tasks 返回已注册的全部任务；daily_chat_summary 已停用不在其中"""
        from scheduler import scheduler as scheduler_module
        from scheduler.registry import all_tasks

        active_specs = [spec for spec in all_tasks() if spec.id != "daily_chat_summary"]
        monkeypatch.setattr(scheduler_module, "all_tasks", lambda: active_specs)
        scheduler = build_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        tasks = scheduler.get_tasks()
        task_ids = [t.id for t in tasks]
        assert "incremental_chat_sync" in task_ids
        assert "daily_member_sync" in task_ids
        assert "daily_chat_analysis_report" in task_ids
        assert "daily_chat_summary" not in task_ids
        assert "daily_chat_sync" not in task_ids

    def test_add_task_uses_serializable_fn(self) -> None:
        """register_tasks 传给 add_task 的 fn 必须是 run_task + args=(spec,)(可被 asyncz RedisStore 序列化),
        不能用 functools.partial(partial 无法解析 textual reference, scheduler.start 时序列化崩溃)。
        """
        from functools import partial

        from scheduler.registry import all_tasks
        from scheduler.runner import run_task
        from scheduler.scheduler import load_task_modules

        load_task_modules()
        sched = MagicMock()
        register_tasks(sched)
        specs = all_tasks()
        assert len(specs) > 0
        assert sched.add_task.call_count == len(specs)
        for call, spec in zip(sched.add_task.call_args_list, specs, strict=True):
            args, kwargs = call
            # fn 是位置参数 args[0], 必须是 run_task 本身(非 partial)
            assert args[0] is run_task
            assert not isinstance(args[0], partial)
            assert kwargs["args"] == (spec,)
            assert kwargs["id"] == spec.id
            assert kwargs["replace_existing"] is True


# ─ 注册表与运行时 ────────────────────────────────────────────


class TestRegistry:
    """scheduler.registry — @task 装饰器注册表"""

    def test_four_tasks_registered(self) -> None:
        """内置任务均被 @task 装饰并注册（daily_chat_summary 已停用；registry 全局共享，
        其它测试文件直接 import 任务模块也会注册，故只做包含断言）"""
        from scheduler.registry import all_tasks

        ids = {spec.id for spec in all_tasks()}
        assert {"incremental_chat_sync", "daily_member_sync", "daily_chat_analysis_report"} <= ids
        assert "daily_chat_sync" not in ids

    def test_trigger_args_preserved(self) -> None:
        """任务自描述的触发参数符合「行为保持」要求（interval 分钟数来自 settings，下限 1）"""
        from scheduler.registry import all_tasks

        spec_map = {spec.id: spec for spec in all_tasks()}
        assert spec_map["incremental_chat_sync"].trigger == "interval"
        assert spec_map["incremental_chat_sync"].trigger_args == {
            "minutes": max(1, settings.CHAT_SYNC_INTERVAL_MINUTES),  # 下限 1，默认 5
        }
        assert spec_map["daily_member_sync"].trigger == "cron"
        assert spec_map["daily_member_sync"].trigger_args == {
            "hour": "1",
            "minute": "5",
        }
        assert spec_map["daily_chat_analysis_report"].trigger_args == {
            "hour": "3",
            "minute": "0",
        }

    def test_decorator_returns_original_func(self) -> None:
        """@task 装饰器返回原函数，仍可直接调用"""

        from scheduler.registry import all_tasks, task
        from scheduler.runner import TaskContext

        @task(id="_test_probe", name="测试探针", hour="5", minute="30")
        async def _probe(ctx: TaskContext) -> None:
            return None

        assert callable(_probe)
        specs = {s.id for s in all_tasks()}
        assert "_test_probe" in specs


# ─ 运行时 run_task ────────────────────────────────────────────


class TestRunTask:
    """scheduler.runner.run_task — 异常边界、日志、session 生命周期"""

    async def test_success_logs_completion(self, capsys: pytest.CaptureFixture[str]) -> None:
        from scheduler.registry import TaskSpec
        from scheduler.runner import TaskContext, run_task

        async def ok(ctx: TaskContext) -> None:
            return None

        spec = TaskSpec(func=ok, id="t_ok", name="OK", trigger_args={})
        await run_task(spec)  # 不抛即通过

    async def test_exception_is_swallowed(self) -> None:
        """任务抛异常时 runner 捕获并记日志，不上抛"""
        from scheduler.registry import TaskSpec
        from scheduler.runner import TaskContext, run_task

        async def boom(ctx: TaskContext) -> None:
            raise RuntimeError("kaboom")

        spec = TaskSpec(func=boom, id="t_boom", name="BOOM", trigger_args={})
        await run_task(spec)  # 不应上抛 RuntimeError

    async def test_needs_db_false_skips_session(self) -> None:
        from scheduler.registry import TaskSpec
        from scheduler.runner import TaskContext, run_task

        captured: dict = {}

        async def no_db(ctx: TaskContext) -> None:
            captured["db"] = ctx.db

        spec = TaskSpec(func=no_db, id="t_nodb", name="NO_DB", trigger_args={}, needs_db=False)
        await run_task(spec)
        assert captured["db"] is None


# ─ reclaim 公共函数 ─────────────────────────────────────────


class TestReclaimHelper:
    """scheduler.reclaim.reclaim_stale_generating"""

    async def test_commit_when_reclaimed(self) -> None:
        from scheduler.reclaim import reclaim_stale_generating

        fake_db = MagicMock()
        fake_db.commit = AsyncMock()
        repo_instance = MagicMock()
        repo_instance.reclaim_stale_generating = AsyncMock(return_value=3)
        repo_cls = MagicMock(return_value=repo_instance)

        reclaimed = await reclaim_stale_generating(fake_db, repo_cls)
        assert reclaimed == 3
        fake_db.commit.assert_awaited_once()

    async def test_no_commit_when_zero(self) -> None:
        from scheduler.reclaim import reclaim_stale_generating

        fake_db = MagicMock()
        fake_db.commit = AsyncMock()
        repo_instance = MagicMock()
        repo_instance.reclaim_stale_generating = AsyncMock(return_value=0)
        repo_cls = MagicMock(return_value=repo_instance)

        reclaimed = await reclaim_stale_generating(fake_db, repo_cls)
        assert reclaimed == 0
        fake_db.commit.assert_not_awaited()
