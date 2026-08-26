#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_request_log_middleware.py
# @Author: 金松
# @Date: 2026/8/25
# @Desc: request_log 中间件单元测试 — /health 跳过请求日志, 业务路径正常记录

from typing import List

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middlewares.request_log import setup_request_log_middleware
from utils import logger_setup


def _build_client() -> TestClient:
    """
    构建仅挂 request_log 中间件 + /health 路由的测试应用 (无 DB 依赖)
    :return: 测试客户端
    :rtype: TestClient
    """
    app = FastAPI()
    setup_request_log_middleware(app)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/demo")
    async def demo() -> dict:
        return {"data": 1}

    return TestClient(app)


class TestRequestLogMiddleware:
    """request_log 中间件 /health 跳过行为测试"""

    def test_health_no_request_log(self, caplog, monkeypatch) -> None:
        """/health 请求不应产生 请求开始/请求结束 日志"""
        messages: List[str] = []

        def _fake_info(message, *args, **kwargs) -> None:
            messages.append(str(message))

        monkeypatch.setattr(logger_setup.logger, "info", _fake_info)
        client = _build_client()
        response = client.get("/health")
        assert response.status_code == 200
        assert messages == []

    def test_normal_path_logged(self, monkeypatch) -> None:
        """业务路径请求应正常产生 请求开始/请求结束 两条日志"""
        messages: List[str] = []

        def _fake_info(message, *args, **kwargs) -> None:
            messages.append(str(message))

        monkeypatch.setattr(logger_setup.logger, "info", _fake_info)
        client = _build_client()
        response = client.get("/demo")
        assert response.status_code == 200
        # 请求开始 + 请求结束
        assert len(messages) == 2
        assert "请求开始" in messages[0]
        assert "请求结束" in messages[1]
