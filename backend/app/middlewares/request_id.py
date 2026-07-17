#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: request_id.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: Request-ID 中间件 — 从 X-Request-Id 请求头获取追踪 ID，注入日志上下文

from uuid import uuid4

from fastapi import FastAPI, Request

from utils.logger_setup import set_request_id


def setup_request_id_middleware(app: FastAPI) -> None:
    """
    配置 Request-ID 中间件
    优先读取请求头 X-Request-Id，不存在则自动生成 uuid4().hex
    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """

    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id", uuid4().hex)
        set_request_id(request_id)
        response = await call_next(request)
        return response
