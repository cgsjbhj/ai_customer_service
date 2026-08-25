#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: health_access_filter.py
# @Author: 金松
# @Date: 2026/8/25
# @Desc: uvicorn access 日志过滤器 — 丢弃 /health 探活请求的 access 日志, 避免 k8s 高频探活刷屏

import logging


class HealthAccessFilter(logging.Filter):
    """
    过滤 uvicorn.access 中 /health 请求的日志记录

    uvicorn 的 access logger 以 record.args 传递 (client_addr, method, full_path, http_version, status_code),
    按位置取 method/full_path 判定是否为 /health 探活请求, 命中则丢弃该条日志。
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """
        判定日志记录是否放行
        :param record: 标准 logging 日志记录
        :type record: logging.LogRecord
        :return: True 表示放行 (非 /health 请求), False 表示丢弃 (/health 请求)
        :rtype: bool
        """
        args = record.args
        if not isinstance(args, tuple) or len(args) < 3:
            return True
        # uvicorn access 格式: (client_addr, method, full_path, http_version, status_code)
        full_path = args[2]
        return full_path != "/health"


def setup_health_access_filter() -> None:
    """
    将 HealthAccessFilter 挂载到 uvicorn.access logger

    在 app.main 模块加载时调用一次 (import 即生效, 兼容 `python -m app.main` 与命令行 uvicorn 两种启动方式)。
    """
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.addFilter(HealthAccessFilter())
