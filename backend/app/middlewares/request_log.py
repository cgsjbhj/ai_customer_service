#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: request_log.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 请求日志中间件 — 记录每次请求的开始和结束 (含 URI / 状态码 / 耗时)

import time

from fastapi import FastAPI, Request

from utils.logger_setup import logger, set_request_uri


def setup_request_log_middleware(app: FastAPI) -> None:
    """
    配置请求日志中间件
    记录请求开始和结束日志，日志中自动携带 uri 字段
    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        uri = request.url.path
        method = request.method

        # 设置 URI 上下文，后续日志自动携带该字段
        set_request_uri(uri)

        # /health 为 k8s 高频探活请求, 无诊断价值, 跳过请求开始/结束日志
        if uri == "/health":
            return await call_next(request)

        logger.info("请求开始: {} {}", method, uri)
        start = time.time()

        response = await call_next(request)

        cost_ms = int((time.time() - start) * 1000)
        logger.info("请求结束: {} {} -> {} ({}ms)", method, uri, response.status_code, cost_ms)

        return response
