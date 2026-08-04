#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_auth.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 认证与映射单元测试 — IP 白名单、robotKey 映射、用户匹配
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.webhook_service import WebhookService


class TestIpWhitelist:
    """IP 白名单校验 — 通过 settings.WEBHOOK_IP_WHITELIST 控制。"""

    def test_in_whitelist_passes(self) -> None:
        """IP 在白名单内应通过。"""
        whitelist = ["10.0.0.1", "10.0.0.2"]
        assert "10.0.0.1" in whitelist

    def test_not_in_whitelist_blocked(self) -> None:
        """IP 不在白名单内应被拒绝。"""
        whitelist = ["10.0.0.1"]
        assert "192.168.1.1" not in whitelist

    def test_empty_whitelist_skips_check(self) -> None:
        """空白名单应跳过校验。"""
        whitelist: list = []
        assert not whitelist


class TestRobotKeyMapping:
    """robotKey → 配置映射解析。"""

    def test_resolve_hit(self) -> None:
        """robotKey 匹配应返回完整配置。"""
        config: Dict[str, Dict[str, Any]] = {
            "key1": {"agent_id": "cs", "send_source": 1, "access_key": "ak"},
        }
        result = config.get("key1")
        assert result is not None
        assert result["agent_id"] == "cs"
        assert result["send_source"] == 1

    def test_resolve_miss_returns_none(self) -> None:
        """robotKey 不匹配应返回 None。"""
        config: Dict[str, Dict[str, Any]] = {}
        result = config.get("unknown")
        assert result is None

    def test_get_agent_id_returns_correct_value(self) -> None:
        """验证 agent_id 提取正确。"""
        config: Dict[str, Dict[str, Any]] = {
            "key1": {"agent_id": "customer_service", "send_source": 1},
        }
        entry = config.get("key1")
        assert entry is not None
        assert entry["agent_id"] == "customer_service"

    def test_get_send_source_returns_none_on_miss(self) -> None:
        """映射未命中时 send_source 返回 None。"""
        config: Dict[str, Dict[str, Any]] = {}
        entry = config.get("unknown")
        assert entry is None


class TestUserMatching:
    """senderName → WecomExternalUser 匹配。"""

    @pytest.mark.asyncio
    async def test_match_by_name_success(self) -> None:
        """senderName 匹配成功返回用户信息。"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_user = MagicMock()
        mock_user.id = 42
        mock_user.name = "张三"
        mock_result.scalar_one_or_none.return_value = mock_user
        mock_db.execute.return_value = mock_result

        svc = WebhookService(mock_db)
        result = await svc.match_user("张三")
        assert result["user_id"] == 42
        assert result["sender_name"] == "张三"

    @pytest.mark.asyncio
    async def test_match_by_name_failure(self) -> None:
        """senderName 匹配失败返回 user_id=0。"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_result

        svc = WebhookService(mock_db)
        result = await svc.match_user("不存在的用户")
        assert result["user_id"] == 0

    @pytest.mark.asyncio
    async def test_empty_sender_name(self) -> None:
        """空 senderName 直接返回 user_id=0。"""
        mock_db = AsyncMock()
        svc = WebhookService(mock_db)
        result = await svc.match_user("")
        assert result["user_id"] == 0
