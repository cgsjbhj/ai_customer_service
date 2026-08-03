#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/main.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 定时调度器独立进程启动入口 — 初始化日志 + 连接 Redis + 启动 Asyncz 消费循环
# 用法: cd backend && uv run python -m scheduler.main

import asyncio
from datetime import datetime

# ⚠ 预加载 C-SDK: 必须在导入任何 utils.* 模块之前,
#    否则 python:3.12-slim 容器环境中 libc free() 会崩溃
from scheduler.chat_sync._preload import (
    PRELOADED_LIB,
    PRELOADED_LIB_PATH,
)  # noqa: F401  # isort: skip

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
