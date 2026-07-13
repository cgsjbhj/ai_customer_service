#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: utils/scheduler.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: APScheduler 调度器配置 — AsyncIOScheduler + RedisJobStore 持久化, 供独立调度进程使用
# 用法: 由 scheduler/main.py 导入并调用 run_scheduler() 启动

import os
from typing import Optional

import redis as sync_redis
from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from utils.constants import DEFAULT_REDIS_URL
from utils.logger_setup import logger

# ──────────────────────────────────────────────
# Job Store — 复用 Redis，持久化 + 分布式互斥
# ──────────────────────────────────────────────
def _create_jobstore(redis_url: Optional[str] = None) -> RedisJobStore:
    """
    创建 RedisJobStore 实例

    :param redis_url: Redis 连接 URL, 默认从环境变量 FASTSTREAM_REDIS_URL 或常量中读取
    :return: RedisJobStore 实例
    :rtype: RedisJobStore
    """
    url = redis_url or os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)
    # 使用 sync redis 解析连接 URL，提取 host/port/db/password
    conn_kwargs = sync_redis.from_url(url).connection_pool.connection_kwargs
    return RedisJobStore(
        host=conn_kwargs.get("host", "127.0.0.1"),
        port=conn_kwargs.get("port", 6379),
        db=conn_kwargs.get("db", 0),
        password=conn_kwargs.get("password"),
        ssl=conn_kwargs.get("ssl", False),
        jobs_key="scheduler:jobs",
        run_times_key="scheduler:run_times",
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
    jobstore = _create_jobstore(redis_url)
    executors = {
        "default": AsyncIOExecutor(),
    }
    job_defaults = {
        "coalesce": True,       # 多个遗漏的调度合并为一次执行
        "max_instances": 1,     # 同一任务不并发执行（分布式场景保证互斥）
        "misfire_grace_time": 300,  # 遗漏执行在 5 分钟内允许补跑
    }

    scheduler = AsyncIOScheduler(
        jobstores={"default": jobstore},
        executors=executors,
        job_defaults=job_defaults,
        timezone="Asia/Shanghai",
    )

    return scheduler


# ──────────────────────────────────────────────
# 固定后台维护任务注册
# ──────────────────────────────────────────────
# 在此处按 cron 表达式注册所有定时任务。
# 使用 scheduler.add_job(...) 而非装饰器，便于 RedisJobStore 持久化。
# 首次注册后任务信息存储在 Redis 中，重启自动恢复。

_REGISTERED = False


async def _sample_task() -> None:
    """
    示例任务：打印日志（可替换为真实维护任务）
    """
    logger.info("定时任务触发 _sample_task")


def register_tasks(scheduler: AsyncIOScheduler) -> None:
    """
    注册所有固定后台维护任务到调度器。
    可多次安全调用，只有首次生效（通过 _REGISTERED 标志防止重复注册）。

    :param scheduler: AsyncIOScheduler 实例
    """
    global _REGISTERED  # noqa: PLW0603
    if _REGISTERED:
        logger.debug("定时任务已注册, 跳过重复注册")
        return

    # ── 示例：每分钟执行一次（仅用于验证） ──
    scheduler.add_job(
        _sample_task,
        trigger="cron",
        minute="*",
        id="sample_task",
        replace_existing=True,
        name="示例定时任务-每分钟执行",
    )

    # ── 在此处添加更多固定维护任务 ──
    # scheduler.add_job(
    #     your_async_func,
    #     trigger="cron",
    #     hour="3",               # 每天凌晨 3 点
    #     id="clean_expired_sessions",
    #     replace_existing=True,
    #     name="清理过期会话",
    # )

    _REGISTERED = True
    logger.info("定时任务注册完成, jobstore=RedisJobStore")


# ──────────────────────────────────────────────
# 统一启动入口
# ──────────────────────────────────────────────
async def run_scheduler(redis_url: Optional[str] = None) -> None:
    """
    创建调度器 → 注册任务 → 启动（协程，持续阻塞直到进程退出）。

    :param redis_url: Redis 连接 URL，默认从环境变量或常量读取
    """
    import asyncio

    scheduler = create_scheduler(redis_url)
    register_tasks(scheduler)

    url_display = redis_url or os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)
    safe_url = url_display.replace(":foobared@", ":****@") if ":foobared@" in url_display else url_display
    logger.info(f"调度器启动完成: jobstore=RedisJobStore url={safe_url} timezone=Asia/Shanghai")

    scheduler.start()

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度器收到退出信号, 正在关闭...")
        scheduler.shutdown(wait=True)
        logger.info("调度器已关闭")
