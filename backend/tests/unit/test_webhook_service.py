#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_service.py
# @Author: 金松
# @Date: 2026/9/14
# @Desc: Webhook 会话映射服务单元测试 (Lua 原子解析 + 回复侧 TTL 刷新)
from unittest.mock import AsyncMock, patch

import pytest

from app.services.webhook_service import _SESSION_TTL, WebhookService

_CONV_ID = "R:10742606173158961"
_SESSION_KEY = f"webhook:session:{_CONV_ID}"


def _mock_redis(lua_result: object = None) -> AsyncMock:
    """构造带 Lua 返回值的 redis 客户端 mock"""
    redis = AsyncMock()
    if lua_result is not None:
        redis.execute_lua_script.return_value = lua_result
    return redis


class TestResolveSession:
    """Lua 原子解析 conversationId → session_id。"""

    @pytest.mark.asyncio
    async def test_hit_returns_existing_session(self) -> None:
        """脚本命中: 返回既有 session_id, 传参含 key/TTL/候选 uuid。"""
        redis = _mock_redis("existing-session-id")
        with patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)):
            result = await WebhookService().resolve_session(_CONV_ID)

        assert result == "existing-session-id"
        args = redis.execute_lua_script.call_args[0]
        assert args[0] == "webhook_session"
        assert args[1] == _SESSION_KEY
        assert args[2] == _SESSION_TTL
        assert isinstance(args[3], str) and args[3]  # 候选 uuid

    @pytest.mark.asyncio
    async def test_miss_returns_candidate_uuid(self) -> None:
        """脚本未命中: 返回 Python 侧预生成的候选 uuid (脚本回显候选值)。"""
        redis = AsyncMock()

        def _echo_candidate(_name: str, _key: str, _ttl: int, candidate: str) -> str:
            return candidate

        redis.execute_lua_script.side_effect = _echo_candidate
        with patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)):
            result = await WebhookService().resolve_session(_CONV_ID)

        assert result == redis.execute_lua_script.call_args[0][3]

    @pytest.mark.asyncio
    async def test_lua_failure_raises(self) -> None:
        """脚本执行失败 (返回 False): fail-loud 抛错, 不降级。"""
        redis = _mock_redis(False)
        with (
            patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)),
            pytest.raises(RuntimeError),
        ):
            await WebhookService().resolve_session(_CONV_ID)

    @pytest.mark.asyncio
    async def test_non_string_result_raises(self) -> None:
        """脚本返回非字符串 (如整数): 视为解析失败抛错。"""
        redis = _mock_redis(12345)
        with (
            patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)),
            pytest.raises(RuntimeError),
        ):
            await WebhookService().resolve_session(_CONV_ID)


class TestRefreshSessionTtl:
    """回复侧 TTL 刷新 (仅续期不复活)。"""

    @pytest.mark.asyncio
    async def test_expire_called_with_key_and_ttl(self) -> None:
        """映射存在: 对正确的 key 以 600s 续期并透传结果。"""
        redis = _mock_redis()
        redis.expire.return_value = True
        with patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)):
            result = await WebhookService().refresh_session_ttl(_CONV_ID)

        assert result is True
        redis.expire.assert_awaited_once_with(_SESSION_KEY, _SESSION_TTL)

    @pytest.mark.asyncio
    async def test_missing_mapping_returns_false(self) -> None:
        """映射已过期: expire 返回 False, 不重建。"""
        redis = _mock_redis()
        redis.expire.return_value = False
        with patch("app.services.webhook_service.get_redis_client", new=AsyncMock(return_value=redis)):
            result = await WebhookService().refresh_session_ttl(_CONV_ID)

        assert result is False
