#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_yjy_adapter.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: 有机云适配器单元测试 — 登录、token 缓存、发送消息、401 重试
import json
import time
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.adapters.yjy_adapter import _AUTH_ERROR_CODE, YJYAdapter

_YJY_CONFIG: Dict[str, Any] = {
    "access_key": "test-access-key",
    "access_secret": "test-access-secret",
    "api_base_url": "https://yjy.example.com",
    "agent_id": "customer_service",
    "send_source": 1,
}


class TestYJYLogin:
    """有机云登录鉴权。"""

    @pytest.mark.asyncio
    async def test_login_returns_token(self) -> None:
        """首次登录应返回 token 并缓存到 Redis。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                mock_resp = MagicMock()
                mock_resp.json.return_value = {
                    "code": "0",
                    "data": {"accessToken": "token-abc", "expireMinutes": 120},
                }
                mock_resp.raise_for_status.return_value = None
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)

                token = await adapter.login()
                assert token == "token-abc"
                assert mock_client.set.called

    @pytest.mark.asyncio
    async def test_login_uses_cached_token(self) -> None:
        """有效缓存 token 应直接返回，不发起 HTTP 请求。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "cached-token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)
            token = await adapter.login()
            assert token == "cached-token"

    @pytest.mark.asyncio
    async def test_login_expired_token_refreshes(self) -> None:
        """过期 token 应重新登录。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) - 3600
            cached = json.dumps({"accessToken": "expired-token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                mock_resp = MagicMock()
                mock_resp.json.return_value = {
                    "code": "0",
                    "data": {"accessToken": "new-token", "expireMinutes": 120},
                }
                mock_resp.raise_for_status.return_value = None
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)

                token = await adapter.login()
                assert token == "new-token"


class TestYJYSendMessage:
    """有机云发送消息。"""

    @pytest.mark.asyncio
    async def test_send_text_message(self) -> None:
        """发送文本消息成功。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                mock_resp = MagicMock()
                mock_resp.json.return_value = {"code": "202", "msg": "ok"}
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)

                ok = await adapter.send_message("hello", "conv-1", False, "text")
                assert ok is True

    @pytest.mark.asyncio
    async def test_send_image_message(self) -> None:
        """发送图片消息成功。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                mock_resp = MagicMock()
                mock_resp.json.return_value = {"code": "202", "msg": "ok"}
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)

                ok = await adapter.send_message("", "conv-1", False, "image", pic="https://cos.example.com/img.png")
                assert ok is True


class TestYJYRetry:
    """401 重试逻辑。"""

    @pytest.mark.asyncio
    async def test_401_retry_success(self) -> None:
        """第一次 401 后重试成功。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                resp_401 = MagicMock()
                resp_401.json.return_value = {
                    "code": _AUTH_ERROR_CODE,
                    "msg": "auth failed",
                }
                resp_ok = MagicMock()
                resp_ok.json.return_value = {"code": "202", "msg": "ok"}
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(side_effect=[resp_401, resp_ok])

                ok = await adapter.send_message("hello", "conv-1", False, "text")
                assert ok is True

    @pytest.mark.asyncio
    async def test_401_all_retries_fail(self) -> None:
        """连续 401 重试耗尽后返回 False。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                resp_401 = MagicMock()
                resp_401.json.return_value = {
                    "code": _AUTH_ERROR_CODE,
                    "msg": "auth failed",
                }
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=resp_401)

                ok = await adapter.send_message("hello", "conv-1", False, "text")
                assert ok is False

    @pytest.mark.asyncio
    async def test_other_error_no_retry(self) -> None:
        """非 401 错误不重试直接返回 False。"""
        with patch("app.adapters.yjy_adapter.get_redis_client") as mock_redis:
            expire_at = int(time.time()) + 3600
            cached = json.dumps({"accessToken": "token", "expireAt": expire_at})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached
            mock_redis.return_value = mock_client

            adapter = YJYAdapter("robot-key-1", _YJY_CONFIG)

            with patch("httpx.AsyncClient") as mock_http:
                resp_err = MagicMock()
                resp_err.json.return_value = {"code": 5000, "msg": "server busy"}
                mock_http.return_value.__aenter__.return_value.post = AsyncMock(return_value=resp_err)

                ok = await adapter.send_message("hello", "conv-1", False, "text")
                assert ok is False
