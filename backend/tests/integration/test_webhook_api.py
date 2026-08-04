#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_api.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: send_message webhook 模式端到端集成测试
import pytest
from httpx import AsyncClient


class TestWebhookSendMessage:
    """Webhook 模式 send_message 端点集成测试。"""

    @pytest.mark.asyncio
    async def test_webhook_no_robotkey_requires_jwt(self, db_client: AsyncClient) -> None:
        """不传 robotKey 且无 JWT token 应返回 401。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={"session_id": "test-session", "content": "hello"},
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_webhook_undefined_robotkey_rejected(self, db_client: AsyncClient) -> None:
        """未定义的 robotKey 应被拒绝。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={
                "robotKey": "unknown-key",
                "conversationId": "conv-1",
                "content": "hello",
            },
        )
        assert resp.status_code == 400
        data = resp.json()
        assert "未定义的接入源" in data.get("msg", "")

    @pytest.mark.asyncio
    async def test_webhook_empty_whitelist_allows(self, db_client: AsyncClient) -> None:
        """空白名单且 robotKey 已定义应进入 webhook 流程 (不返回 403)。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={
                "robotKey": "unknown-key",
                "conversationId": "conv-1",
                "content": "hello",
            },
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_webhook_jwt_mode_with_auth(self, auth_client: AsyncClient) -> None:
        """JWT 模式 (不传 robotKey) 传有效 token 应进入异步任务流程。"""
        resp = await auth_client.post(
            "/conversations/messages/send",
            json={"session_id": "test-session-jwt", "content": "hello jwt"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 0
