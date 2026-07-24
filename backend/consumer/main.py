#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: consumer/main.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 异步任务消费者独立进程启动入口 (初始化日志 + 连接 Redis + 启动 broker 消费循环)
# 用法: cd backend && uv run python -m consumer.main
import asyncio

from faststream import FastStream

from utils.constants import CONSUMER_GROUP, TASK_STREAM
from utils.consumer import broker
from utils.logger_setup import logger


def main() -> None:
    """
    启动消费者进程: FastStream 生命周期内自动连接 Redis 并运行消费循环 (阻塞)

    日志已由 utils.logger_setup 在导入时初始化 (含 request-id 注入)。
    """
    logger.info(f"启动消费者进程: stream={TASK_STREAM}, group={CONSUMER_GROUP}")
    app = FastStream(broker)
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
