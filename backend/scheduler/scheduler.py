#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/scheduler.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: Asyncz 调度器配置 — AsyncIOScheduler + RedisStore 持久化, 供独立调度进程使用
# 用法: 由 scheduler/main.py 导入并调用 run_scheduler() 启动

import asyncio
from typing import Optional

import redis as sync_redis
from asyncz.executors.asyncio import AsyncIOExecutor
from asyncz.schedulers.asyncio import AsyncIOScheduler
from asyncz.stores.redis import RedisStore

from app.core.config import settings
from scheduler.chat_analysis.report_task import daily_chat_analysis_report
from scheduler.chat_summary.summary_task import daily_chat_summary
from scheduler.chat_sync.cleanup_expired_task import cleanup_expired_chat_records
from scheduler.chat_sync.sync_task import daily_chat_sync
from scheduler.file_cleanup.cleanup_task import cleanup_pending_file_records
from utils.logger_setup import logger


# ──────────────────────────────────────────────
# Store — 复用 Redis，持久化 + 分布式互斥
# ──────────────────────────────────────────────
def _create_store(redis_url: Optional[str] = None) -> RedisStore:
    """
    创建 RedisStore 实例

    :param redis_url: Redis 连接 URL, 默认从环境变量 FASTSTREAM_REDIS_URL 或常量中读取
    :return: RedisStore 实例
    :rtype: RedisStore
    """
    url = redis_url or settings.FASTSTREAM_REDIS_URL
    # 使用 sync redis 解析连接 URL，提取 host/port/database/password
    conn_kwargs = sync_redis.from_url(url).connection_pool.connection_kwargs
    return RedisStore(
        host=conn_kwargs.get("host", "127.0.0.1"),
        port=conn_kwargs.get("port", 6379),
        database=conn_kwargs.get("db", 0),
        password=conn_kwargs.get("password"),
        ssl=conn_kwargs.get("ssl", False),
        tasks_key="asyncz:tasks",
        run_times_key="asyncz:run_times",
    )


# ──────────────────────────────────────────────
# 调度器构建
# ──────────────────────────────────────────────
def create_scheduler(redis_url: Optional[str] = None) -> AsyncIOScheduler:
    """
    创建并返回一个配置好的 AsyncIOScheduler

    :param redis_url: Redis 连接 URL，默认从环境变量或常量读取
    :return: 已配置的调度器实例
    :rtype: AsyncIOScheduler
    """
    store = _create_store(redis_url)
    executors = {
        "default": AsyncIOExecutor(),
    }
    task_defaults = {
        "coalesce": True,  # 多个遗漏的调度合并为一次执行
        "max_instances": 1,  # 同一任务不并发执行（分布式场景保证互斥）
        "mistrigger_grace_time": 300,  # 遗漏执行在 5 分钟内允许补跑
    }

    scheduler = AsyncIOScheduler(
        stores={"default": store},
        executors=executors,
        task_defaults=task_defaults,
        timezone="Asia/Shanghai",
    )

    return scheduler


# ──────────────────────────────────────────────
# 固定后台维护任务注册
# ──────────────────────────────────────────────
# 在此处按 cron 表达式注册所有定时任务。
# 使用 scheduler.add_task(...) 而非装饰器，便于 RedisStore 持久化。
# 首次注册后任务信息存储在 Redis 中，重启自动恢复。

_state: dict = {"registered": False}


def register_tasks(scheduler: AsyncIOScheduler) -> None:
    """
    注册所有固定后台维护任务到调度器。
    可多次安全调用，只有首次生效（通过 _REGISTERED 标志防止重复注册）。

    :param scheduler: AsyncIOScheduler 实例
    """
    if _state["registered"]:
        logger.debug("定时任务已注册, 跳过重复注册")
        return

    # ── 每日凌晨 1:00 采集企微群聊记录 ──
    scheduler.add_task(
        daily_chat_sync,
        trigger="cron",
        hour="1",
        minute="0",
        id="daily_chat_sync",
        replace_existing=True,
        name="每日企微群聊记录采集",
        # 允许任务延迟1小时执行
        mistrigger_grace_time=3600,
    )

    # # ── 每日 1:30 群聊记录 30 天过期清理 (须在 daily_chat_sync 采集之后运行) ──
    # scheduler.add_task(
    #     cleanup_expired_chat_records,
    #     trigger="cron",
    #     hour="1",
    #     minute="30",
    #     id="cleanup_expired_chat_records",
    #     replace_existing=True,
    #     name="群聊记录30天过期清理",
    # )

    # ── 每 5 分钟文件资产归零兜底清理 (COS 删除失败重试) ──
    scheduler.add_task(
        cleanup_pending_file_records,
        trigger="interval",
        minutes=settings.KNOWLEDGE_CLEANUP_INTERVAL_MINUTES,
        id="cleanup_pending_file_records",
        replace_existing=True,
        name="知识库文件资产归零兜底清理",
    )
    scheduler.add_task(
        daily_chat_summary,
        trigger="cron",
        hour="3",
        minute="0",
        id="daily_chat_summary",
        replace_existing=True,
        name="每日群日聊天运营摘要",
        # 允许任务延迟1小时执行
        mistrigger_grace_time=3600,
    )
    # ── 每日凌晨 03:00 生成前一日跨群聊天分析报告 ──
    scheduler.add_task(
        daily_chat_analysis_report,
        trigger="cron",
        hour="3",
        minute="0",
        id="daily_chat_analysis_report",
        replace_existing=True,
        name="每日聊天记录分析报告",
        # 允许任务延迟1小时执行
        mistrigger_grace_time=3600,
    )

    _state["registered"] = True
    logger.info("定时任务注册完成, store=RedisStore")


# ──────────────────────────────────────────────
# 统一启动入口
# ──────────────────────────────────────────────
async def run_scheduler(redis_url: Optional[str] = None) -> None:
    """
    创建调度器 → 注册任务 → 启动（协程，持续阻塞直到进程退出）。

    :param redis_url: Redis 连接 URL，默认从环境变量或常量读取
    """
    scheduler = create_scheduler(redis_url)
    register_tasks(scheduler)

    url_display = redis_url or settings.FASTSTREAM_REDIS_URL
    safe_url = url_display.replace(":foobared@", ":****@") if ":foobared@" in url_display else url_display
    logger.info(f"调度器启动完成: store=RedisStore url={safe_url} timezone=Asia/Shanghai")

    scheduler.start()

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度器收到退出信号, 正在关闭...")
        scheduler.shutdown(wait=True)
        logger.info("调度器已关闭")
