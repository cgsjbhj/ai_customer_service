#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_health.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 健康检查端点集成测试

from fastapi.testclient import TestClient

from app.core.constants import ErrorCode


def test_health_returns_ok(client: TestClient) -> None:
    """
    验证 GET /health 返回 200 且统一响应体 code=0、data.status 为 ok
    :param client: 测试客户端
    :type client: TestClient
    :return: None
    :rtype: None
    """
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["msg"] == "ok"
    assert body["data"]["status"] == "ok"
    assert "env" in body["data"]
    assert "version" in body["data"]


def test_unknown_path_returns_unified_error(client: TestClient) -> None:
    """
    验证未匹配路由返回统一错误结构 {code, msg, data}, code 为业务错误码
    :param client: 测试客户端
    :type client: TestClient
    :return: None
    :rtype: None
    """
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == ErrorCode.NOT_FOUND
    assert "msg" in body
    assert body["data"] is None
