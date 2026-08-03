#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_redis_lock.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: RedisClient 分布式锁单元测试 (acquire_lock / release_lock / lock 上下文管理器)

import uuid
from typing import Dict, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from redis.exceptions import NoScriptError

from app.core.redis import LOCK_DEFAULT_TTL, RedisClient

_KEY = "lock:file_md5:abc123def456abc123def456abc123def4"


def _make_client(set_return: Optional[bool] = True, evalsha_return: int = 1) -> RedisClient:
    """
    构造 _conn 已 mock 的 RedisClient (用唯一 host 规避单例复用)

    :param set_return: acquire_lock 的 SET NX 返回值 (True=抢占成功, None=冲突)
    :type set_return: Optional[bool]
    :param evalsha_return: release_lock 的 Lua evalsha 返回值 (1=释放成功, 0=token 不匹配)
    :type evalsha_return: int
    :return: _conn 已 mock 的 RedisClient 实例
    :rtype: RedisClient
    """
    client = RedisClient(host=f"test-{uuid.uuid4().hex}", port=6379, db=0, password="pw")
    conn = MagicMock()
    conn.ping = AsyncMock()
    conn.set = AsyncMock(return_value=set_return)
    conn.script_load = AsyncMock(return_value="sha1_release")
    conn.evalsha = AsyncMock(return_value=evalsha_return)
    client._conn = conn
    return client


@pytest.fixture(autouse=True)
def _reset_release_lock_sha1(monkeypatch):
    """每个测试前重置 release_lock 模块级 SHA1 缓存, 保证测试隔离 (monkeypatch 自动恢复)"""
    monkeypatch.setattr("app.core.redis._RELEASE_LOCK_SHA1", None)


class TestAcquireLock:
    """acquire_lock: SET NX EX 抢锁"""

    async def test_success_returns_token(self) -> None:
        client = _make_client(set_return=True)
        token = await client.acquire_lock(_KEY)

        assert token is not None
        assert len(token) == 32  # uuid4().hex
        client._conn.set.assert_awaited_once_with(_KEY, token, nx=True, ex=LOCK_DEFAULT_TTL)

    async def test_conflict_returns_none(self) -> None:
        client = _make_client(set_return=None)
        assert await client.acquire_lock(_KEY) is None

    async def test_custom_ttl(self) -> None:
        client = _make_client(set_return=True)
        token = await client.acquire_lock(_KEY, ttl=60)

        assert token is not None
        client._conn.set.assert_awaited_once_with(_KEY, token, nx=True, ex=60)


class TestReleaseLock:
    """release_lock: Lua 校验 token 后 DEL"""

    async def test_correct_token_returns_true(self) -> None:
        client = _make_client(evalsha_return=1)
        ok = await client.release_lock(_KEY, "mytoken")

        assert ok is True
        client._conn.evalsha.assert_awaited_once_with("sha1_release", 1, _KEY, "mytoken")

    async def test_wrong_token_returns_false(self) -> None:
        client = _make_client(evalsha_return=0)
        assert await client.release_lock(_KEY, "wrong") is False

    async def test_noscript_reload_then_evalsha(self) -> None:
        """Redis 清脚本缓存 (FLUSHSCRIPT/重启): evalsha 抛 NoScriptError → 重新 SCRIPT LOAD 后再 EVALSHA"""
        client = _make_client(evalsha_return=1)
        # 首次 evalsha 抛 NoScriptError; 重载后第二次 evalsha 返回 1
        client._conn.evalsha = AsyncMock(side_effect=[NoScriptError("NOSCRIPT"), 1])
        # script_load 两次返回不同 sha1, 区分 "首次缓存" 与 "NoScript 重载" 两次调用
        client._conn.script_load = AsyncMock(side_effect=["sha1_v1", "sha1_v2"])

        ok = await client.release_lock(_KEY, "mytoken")

        assert ok is True
        # script_load 调 2 次: 首次缓存 + NoScript 后重载
        assert client._conn.script_load.await_count == 2
        # 最终 evalsha 用重载后的 sha1_v2
        client._conn.evalsha.assert_awaited_with("sha1_v2", 1, _KEY, "mytoken")


class TestLockContextManager:
    """lock: 上下文管理器自动抢锁/释放"""

    async def test_success_acquires_and_releases(self) -> None:
        client = _make_client(set_return=True, evalsha_return=1)
        async with client.lock(_KEY) as token:
            assert token is not None
            assert len(token) == 32
            captured = token

        # 进入即抢锁
        client._conn.set.assert_awaited_once_with(_KEY, captured, nx=True, ex=LOCK_DEFAULT_TTL)
        # 退出即释放 (仅一次)
        client._conn.evalsha.assert_awaited_once_with("sha1_release", 1, _KEY, captured)

    async def test_acquisition_failure_yields_none_and_skips_release(self) -> None:
        client = _make_client(set_return=None)
        async with client.lock(_KEY) as token:
            assert token is None

        # 抢占失败: 不应触发 release (script_load / evalsha 均不调用)
        client._conn.script_load.assert_not_awaited()
        client._conn.evalsha.assert_not_awaited()

    async def test_body_exception_still_releases(self) -> None:
        client = _make_client(set_return=True, evalsha_return=1)
        holder: Dict[str, Optional[str]] = {}

        with pytest.raises(RuntimeError):
            async with client.lock(_KEY) as token:
                holder["token"] = token
                raise RuntimeError("body 抛异常")

        # 异常路径仍释放锁
        client._conn.evalsha.assert_awaited_once_with("sha1_release", 1, _KEY, holder["token"])
