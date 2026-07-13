#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/main.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 定时调度器独立进程启动入口 — 初始化日志 + 连接 Redis + 启动 APScheduler 消费循环
# 用法: cd backend && uv run python -m scheduler.main

import asyncio

from utils.logger_setup import logger
from utils.scheduler import run_scheduler


def main() -> None:
    """
    启动调度器进程: APScheduler 生命周期内自动连接 Redis 并定时执行注册任务 (阻塞)
    """
    logger.info("启动调度器进程: APScheduler + RedisJobStore")
    asyncio.run(run_scheduler())


if __name__ == "__main__":
    main()
