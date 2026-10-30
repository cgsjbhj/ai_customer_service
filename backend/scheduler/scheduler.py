#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/scheduler.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: Asyncz 调度器配置 — AsyncIOScheduler + RedisStore 持久化, 供独立调度进程使用
# 用法: 由 scheduler/main.py 导入并调用 run_scheduler() 启动
# 新增任务：在 scheduler/<feature>/<name>_task.py 用 @task 声明，并在本文件 _TASK_MODULES 追加模块路径

import asyncio
import contextlib
import importlib
from typing import Optional, Tuple

import redis as sync_redis
from asyncz.exceptions import TaskLookupError
from asyncz.executors.asyncio import AsyncIOExecutor
from asyncz.schedulers.asyncio import AsyncIOScheduler
from asyncz.stores.redis import RedisStore

from app.core.config import settings
from scheduler.registry import all_tasks
from scheduler.runner import run_task
from utils.logger_setup import logger

# RedisStore 持久化键名 — _create_store 与墓碑清理共用，保持一致
_TASKS_KEY = "asyncz:tasks"
_RUN_TIMES_KEY = "asyncz:run_times"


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
        tasks_key=_TASKS_KEY,
        run_times_key=_RUN_TIMES_KEY,
    )


# ──────────────────────────────────────────────
# 调度器构建
# ──────────────────────────────────────────────
def build_scheduler(redis_url: Optional[str] = None) -> AsyncIOScheduler:
    """
    创建并返回一个配置好的 AsyncIOScheduler（未启动）。

    :param redis_url: Redis 连接 URL，默认从环境变量或常量读取
    :return: 已配置但未启动的调度器实例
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

    return AsyncIOScheduler(
        stores={"default": store},
        executors=executors,
        task_defaults=task_defaults,
        timezone="Asia/Shanghai",
    )


# ──────────────────────────────────────────────
# 停用任务墓碑清理 — 直连 Redis store
# ──────────────────────────────────────────────
def _purge_removed_task_defs(redis_url: Optional[str] = None) -> int:
    """
    直接删除 Redis store 中 ``_REMOVED_TASK_IDS`` 的残留任务定义与待触发记录。

    不能走 ``scheduler.delete_task``：asyncz 在 scheduler 未 start（STATE_STOPPED）时
    只搜本进程 pending 列表、够不到 store（asyncz/schedulers/base.py delete_task），
    残留定义会驱动停用任务继续按 cron 触发。故此处用同步 redis 客户端对
    ``asyncz:tasks``（hash）与 ``asyncz:run_times``（zset）直接 HDEL/ZREM。

    :param redis_url: Redis 连接 URL, 默认从环境变量读取
    :return: 实际清除的残留条目数（HDEL 与 ZREM 返回值之和）
    :rtype: int
    """
    if not _REMOVED_TASK_IDS:
        return 0
    client = sync_redis.from_url(redis_url or settings.FASTSTREAM_REDIS_URL)
    removed_defs = client.hdel(_TASKS_KEY, *_REMOVED_TASK_IDS)
    removed_run_times = client.zrem(_RUN_TIMES_KEY, *_REMOVED_TASK_IDS)
    if removed_defs or removed_run_times:
        logger.info(
            "已清理停用任务的 Redis store 残留: ids={} defs_removed={} run_times_removed={}",
            _REMOVED_TASK_IDS,
            removed_defs,
            removed_run_times,
        )
    return removed_defs + removed_run_times


# ──────────────────────────────────────────────
# 任务注册 — 遍历装饰器注册表
# ──────────────────────────────────────────────
def register_tasks(scheduler: AsyncIOScheduler, redis_url: Optional[str] = None) -> None:
    """
    遍历 ``all_tasks()`` 注册到调度器；任务自描述元数据，本函数不含任何具体任务硬编码。
    可多次安全调用：每个任务 add 前先 delete_task 清理同 id 记录（asyncz 未 start 时
    add_task 仅追加 pending 不去重，replace_existing 仅 start 后经 store 层生效）。

    :param scheduler: AsyncIOScheduler 实例
    :param redis_url: Redis 连接 URL, 用于停用任务墓碑清理, 默认从环境变量读取
    """
    _purge_removed_task_defs(redis_url)
    for spec in all_tasks():
        # 幂等：add_task 前先移除同 id 任务（pending 或 store），TaskLookupError 表示首次注册。
        with contextlib.suppress(TaskLookupError):
            scheduler.delete_task(spec.id)
        scheduler.add_task(
            run_task,
            args=(spec,),
            trigger=spec.trigger,
            id=spec.id,
            name=spec.name,
            replace_existing=True,
            **spec.trigger_args,
        )
    logger.info("定时任务注册完成: count={} store=RedisStore", len(all_tasks()))


# ──────────────────────────────────────────────
# 任务模块加载 — 显式 import 触发 @task 注册
# ──────────────────────────────────────────────
# 定时任务模块清单：新增任务在对应子包用 @task 声明后，在此追加一行模块路径。
# 不放在 scheduler/__init__.py 是为了避免「import scheduler 包即连带加载任务模块」的副作用
# （会触发 jieba.initialize()，破坏 C-SDK 预加载顺序，详见 scheduler/main.py 注释）。
_TASK_MODULES: Tuple[str, ...] = (
    "scheduler.chat_analysis.report_task",
    # 每日报告分享链接推送（08:30，REPORT_SHARE_AUTO_PUSH 开关控制）
    "scheduler.chat_analysis.share_push_task",
    # 报告分享文件过期清理（04:00，与 Redis token TTL 同步到期）
    "scheduler.chat_analysis.share_cleanup_task",
    # 每日群日聊天运营摘要（daily_chat_summary）已停用 2026-08-18：
    # 恢复时把下行加回本清单，并从 _REMOVED_TASK_IDS 移除 "daily_chat_summary"。
    # "scheduler.chat_summary.summary_task",
    # 企微群聊记录增量采集（incremental_chat_sync, interval 每 CHAT_SYNC_INTERVAL_MINUTES 分钟；
    # 原每日采集 daily_chat_sync 已高频化停用 2026-10）
    "scheduler.chat_sync.sync_task",
    # 每日企微群成员全量同步（daily_member_sync, 01:05；从采集任务拆出）
    "scheduler.chat_sync.member_sync",
    # 超时回复提醒扫描（reply_timeout_scan, interval 每分钟；开关/阈值走控制中心动态配置, 默认关闭）
    "scheduler.reply_timeout.scan_task",
    # 绑定自动维护（binding_sync_check 02:30 全量比对 + binding_sync_digest 02:35 摘要；mode 默认 review）
    "scheduler.binding_sync.sync_task",
    # 文件兜底定时清理
    # "scheduler.file_cleanup.cleanup_task",
)

# 已停用任务 id 墓碑清单：register_tasks 注册前删除 Redis store 中的残留任务定义，
# 防止停用任务在旧记录驱动下继续触发。恢复任务时务必同步移除对应 id。
_REMOVED_TASK_IDS: Tuple[str, ...] = (
    "daily_chat_summary",  # 每日群日聊天运营摘要（service/repository/测试代码保留，仅停用调度）
    "cleanup_pending_file_records",  # 文件兜底定时清理（_TASK_MODULES 中已注释停用）
    "daily_chat_sync",  # 每日聊天记录采集（已高频化为 incremental_chat_sync interval 任务）
)


def load_task_modules() -> None:
    """
    显式 import 全部任务模块，触发 ``@task`` 装饰器注册到 registry。

    可安全重复调用：``importlib.import_module`` 命中 ``sys.modules`` 缓存，模块体仅执行一次。

    :return: None
    :rtype: None
    """
    for module_name in _TASK_MODULES:
        importlib.import_module(module_name)


# ──────────────────────────────────────────────
# 统一启动入口
# ──────────────────────────────────────────────
async def run_scheduler(redis_url: Optional[str] = None) -> None:
    """
    加载任务模块 → 创建调度器 → 注册任务 → 启动（协程，持续阻塞直到进程退出）。

    :param redis_url: Redis 连接 URL，默认从环境变量或常量读取
    """
    load_task_modules()
    scheduler = build_scheduler(redis_url)
    register_tasks(scheduler, redis_url)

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
