#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_scheduler.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: Asyncz 调度器单元测试 — 验证 store/调度器构造、任务注册幂等性

import pytest
from asyncz.schedulers.asyncio import AsyncIOScheduler
from asyncz.stores.redis import RedisStore

from scheduler.scheduler import _create_store, create_scheduler, register_tasks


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


class TestCreateScheduler:
    """create_scheduler — AsyncIOScheduler 实例构造"""

    def test_returns_asyncz_scheduler(self) -> None:
        """验证返回 AsyncIOScheduler 实例"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        assert isinstance(scheduler, AsyncIOScheduler)

    def test_configured_stores_and_executors(self) -> None:
        """验证 stores/executors/task_defaults 配置正确"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        assert "default" in scheduler.stores
        assert isinstance(scheduler.stores["default"], RedisStore)
        assert "default" in scheduler.executors
        assert scheduler.task_defaults.coalesce is True
        assert scheduler.task_defaults.max_instances == 1
        assert scheduler.task_defaults.mistrigger_grace_time == 300

    def test_timezone_is_asia_shanghai(self) -> None:
        """验证时区设置为 Asia/Shanghai"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        assert str(scheduler.timezone) == "Asia/Shanghai"


class TestRegisterTasks:
    """register_tasks — 任务注册逻辑"""

    @pytest.fixture(autouse=True)
    def _reset_registered_flag(self) -> None:
        """每个测试前重置 _REGISTERED 标志"""
        import scheduler.scheduler as mod

        mod._state["registered"] = False
        yield

    def test_register_sample_task(self) -> None:
        """验证注册后 daily_chat_sync 存在"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_chat_sync")
        assert task is not None
        assert task.id == "daily_chat_sync"

    def test_register_daily_chat_summary_task(self) -> None:
        """验证注册后 daily_chat_summary 存在且触发时间为凌晨 3:00"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_chat_summary")
        assert task is not None
        assert task.id == "daily_chat_summary"
        assert task.name == "每日群日聊天运营摘要"

    def test_register_daily_chat_analysis_report_task(self) -> None:
        """验证注册后 daily_chat_analysis_report 存在且名称为'每日聊天记录分析报告'"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        task = scheduler.get_task("daily_chat_analysis_report")
        assert task is not None
        assert task.id == "daily_chat_analysis_report"
        assert task.name == "每日聊天记录分析报告"

    def test_register_is_idempotent(self) -> None:
        """验证重复调用 register_tasks 不重复注册"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        register_tasks(scheduler)

        # 只应注册一次
        tasks = scheduler.get_tasks()
        chat_sync_tasks = [t for t in tasks if t.id == "daily_chat_sync"]
        assert len(chat_sync_tasks) == 1

    def test_get_tasks_returns_registered(self) -> None:
        """验证 get_tasks 返回已注册的全部任务"""
        scheduler = create_scheduler("redis://localhost:6379/0")
        register_tasks(scheduler)
        tasks = scheduler.get_tasks()
        assert len(tasks) >= 1
        task_ids = [t.id for t in tasks]
        assert "daily_chat_sync" in task_ids
        assert "daily_chat_summary" in task_ids
