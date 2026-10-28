#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_system_configs_api.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置接口集成测试 — 默认回落 / 保存往返 / 值域校验拒绝
#        （spec: system-config「动态配置存取」「超时配置项」）

from typing import Any, Dict

from httpx import AsyncClient


async def _get_reply_timeout(client: AsyncClient) -> Dict[str, Any]:
    resp = await client.post("/system-configs/reply-timeout/get")
    assert resp.status_code == 200
    return resp.json()["data"]


class TestSystemConfigsApi:
    """system-configs 端点。"""

    async def test_get_defaults_when_unconfigured(self, auth_client: AsyncClient) -> None:
        """未配置: 开关关 + 阈值 900 默认回落。"""
        data = await _get_reply_timeout(auth_client)

        assert data["enabled"] is False
        assert data["threshold_seconds"] == 900

    async def test_save_then_get_roundtrip(self, auth_client: AsyncClient) -> None:
        """保存开关与阈值后读回生效值。"""
        resp = await auth_client.post(
            "/system-configs/reply-timeout/save",
            json={"enabled": True, "threshold_seconds": 600},
        )
        assert resp.status_code == 200
        assert resp.json()["data"] == {"enabled": True, "threshold_seconds": 600}

        data = await _get_reply_timeout(auth_client)
        assert data["enabled"] is True and data["threshold_seconds"] == 600

    async def test_invalid_threshold_rejected(self, auth_client: AsyncClient) -> None:
        """阈值越界（0/3601）: 业务错误返回, 原值不变。"""
        await auth_client.post("/system-configs/reply-timeout/save", json={"enabled": False, "threshold_seconds": 900})

        for bad in (0, 3601):
            resp = await auth_client.post(
                "/system-configs/reply-timeout/save",
                json={"enabled": False, "threshold_seconds": bad},
            )
            assert resp.status_code == 400, f"阈值 {bad} 应返回 400"

        data = await _get_reply_timeout(auth_client)
        assert data["threshold_seconds"] == 900

    async def test_generic_get_unconfigured_key_returns_null(self, auth_client: AsyncClient) -> None:
        """通用读取未配置键: value=null 不报错。"""
        resp = await auth_client.post("/system-configs/get", json={"key": "not.exist.key"})
        assert resp.status_code == 200
        assert resp.json()["data"] == {"key": "not.exist.key", "value": None}
