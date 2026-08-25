#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/main.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 定时调度器独立进程启动入口 — 初始化日志 + 连接 Redis + 启动 Asyncz 消费循环
# 用法: cd backend && uv run python -m scheduler.main

# isort: off
import contextlib
import ctypes
import os

# ⚠ 预加载 C-SDK: 必须在任何 scheduler.* / utils.* 模块 import 之前, 直接内联 ctypes.CDLL()。
#    原因: 任务模块经 app.services -> retrieval_service -> tokenizer -> jieba.initialize(),
#    若 jieba 先于 C-SDK 加载, libc 堆分配器进入不一致状态 -> free(): invalid pointer
#    (仅 python:3.12-slim 容器触发)。
#    任务模块的加载入口已收敛到 scheduler.scheduler.run_scheduler() 的 load_task_modules()
#    (不再经 scheduler/__init__.py 的 import 副作用), 但无论何时触发, C-SDK 都必须在此之前加载,
#    故预加载仍须在此处 (任何 scheduler.* import 之前) 直接 CDLL。
#    sdk_wrapper 经 sync_task 运行时间接 import _preload 取 CDLL 句柄,
#    那是第二次 dlopen (引用计数复用同一 handle, 安全), 不影响本处的预加载顺序。
with contextlib.suppress(OSError):
    ctypes.CDLL(os.environ.get("WEWORK_SDK_LIB_PATH", "./lib/libWeWorkFinanceSdk_C.so"))
# isort: on

import asyncio
from datetime import datetime

from scheduler.scheduler import run_scheduler
from utils.logger_setup import logger
from utils.logging_intercept import setup_sqlalchemy_logging


def main() -> None:
    """
    启动调度器进程: Asyncz 生命周期内自动连接 Redis 并定时执行注册任务 (阻塞)
    """
    setup_sqlalchemy_logging()
    logger.info(f"启动定时任务调度器,当前时间:{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    try:
        asyncio.run(run_scheduler())
    finally:
        # 优雅关闭企微推送单例连接池 (未初始化时为幂等空操作)
        from app.core.wecom_app_client import close_wecom_client

        asyncio.run(close_wecom_client())


if __name__ == "__main__":
    main()
