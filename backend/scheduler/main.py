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

# ⚠ 预加载 C-SDK: 必须在 import 任何 scheduler.* 子模块之前, 直接内联 ctypes.CDLL()。
#    原因: `from scheduler.chat_sync._preload import ...` 会先触发 scheduler/__init__.py,
#    而 __init__.py 会 import 任务模块 -> app.services -> retrieval_service ->
#    tokenizer -> jieba.initialize(), 使 jieba 先于 C-SDK 加载, libc 堆分配器进入
#    不一致状态 -> free(): invalid pointer (仅 python:3.12-slim 容器触发)。
#    故预加载不能依赖 _preload 模块的 import 副作用, 必须在此处 (任何 scheduler.* import 之前) 直接 CDLL。
#    sdk_wrapper 经 sync_task -> scheduler/__init__.py 间接 import _preload 取 CDLL 句柄,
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
    asyncio.run(run_scheduler())


if __name__ == "__main__":
    main()
