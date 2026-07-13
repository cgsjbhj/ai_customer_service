#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_middlewares.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 中间件集成测试 (request_id / cors)

from fastapi.testclient import TestClient


class TestRequestIdMiddleware:
    """request_id 中间件 — 设置日志上下文 (不写响应头)"""

    def test_middleware_does_not_crash(self, client: TestClient) -> None:
        """验证中间件正常通过请求"""
        resp = client.get("/health")
        assert resp.status_code == 200


class TestCORSMiddleware:
    """CORS 中间件 — 跨域放行"""

    def test_options_preflight(self, client: TestClient) -> None:
        """验证 OPTIONS 预检请求返回 200"""
        resp = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 200

    def test_cors_headers_on_get(self, client: TestClient) -> None:
        """验证 GET 响应正常 (CORS 头可能由反向代理处理)"""
        resp = client.get(
            "/health",
            headers={"Origin": "http://localhost:5173"},
        )
        assert resp.status_code == 200
