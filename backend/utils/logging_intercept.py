#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: logging_intercept.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 标准 logging → loguru 桥接, 使 SQLAlchemy/asyncpg 等三方库的日志经 loguru 统一输出

import logging
import os
from typing import Union

from utils.logger_setup import DEBUG, logger


class InterceptHandler(logging.Handler):
    """标准 logging.Handler, 将 LogRecord 转发到 loguru"""

    def emit(self, record: logging.LogRecord) -> None:
        # 映射 logging 级名到 loguru 级别
        try:
            level: Union[str, int] = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # 找到真正的调用帧, 跳过 logging 内部栈帧
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back  # type: ignore[assignment]
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def setup_sqlalchemy_logging() -> None:
    """
    将 SQLAlchemy / asyncpg 的标准 logging 桥接到 loguru
    在 scheduler.main 或 app.main 启动时调用一次

    日志级别由环境变量 SQL_LOG_LEVEL 控制:
      - WARNING:         只打印连接异常、连接池耗尽等警告
      - INFO:            打印每条 SQL 语句（不含参数）
      - DEBUG:           打印 SQL 语句 + 参数（量极大，仅在排查时使用）

    当 SQL_LOG_LEVEL 未显式设置时，DEBUG 模式下默认 INFO（打印每条 SQL），
    非 DEBUG 模式下默认 WARNING。
    """
    handler = InterceptHandler()

    level_name = os.environ.get("SQL_LOG_LEVEL", "").upper()
    level_map = {"DEBUG": logging.DEBUG, "INFO": logging.INFO}
    level = level_map.get(level_name, logging.INFO if DEBUG else logging.WARNING)

    for name in [
        "sqlalchemy.engine",
        "sqlalchemy.pool",
        "sqlalchemy.dialects",
        "asyncpg",
    ]:
        target_logger = logging.getLogger(name)
        target_logger.handlers = [handler]
        target_logger.setLevel(level)
        target_logger.propagate = False
