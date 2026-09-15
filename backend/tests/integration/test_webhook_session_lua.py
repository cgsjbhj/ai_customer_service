#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_session_lua.py
# @Author: 金松
# @Date: 2026/9/14
# @Desc: webhook_session.lua 行为级测试 (真实 Redis 执行脚本本体, Redis 不可达自动 skip)
import asyncio
import uuid
from typing import Tuple

import pytest
from redis.asyncio import Redis

import app.core.redis as redis_module
from app.core.redis import RedisClient, get_redis_client
from app.services.webhook_service import _SESSION_TTL, WebhookService


@pytest.fixture(autouse=True)
def _cleanup_redis_instances() -> None:
    """用例前后都清理两套 RedisClient 单例注册表

    类级 (host,port,db) 与模块级 (db→实例) 注册表都要清: 连接池绑定首个事件循环,
    function 级 loop 轮换后复用旧池会报 "Event loop is closed"。
    进入前清理使本文件对先前测试遗留的死连接池免疫 (顺序无关)。
    """
    RedisClient._instances.clear()
    redis_module._instances.clear()
    yield
    RedisClient._instances.clear()
    redis_module._instances.clear()


async def _probe_redis() -> bool:
    """探测 Redis 是否可达, 不可达时本文件全部跳过 (不破坏无 Redis 环境的全量绿)"""
    try:
        client = await get_redis_client()
        conn = await client.get_conn()
        await conn.ping()
        return True
    except Exception:
        return False


@pytest.fixture
async def lua_env() -> Tuple[Redis, str, str]:
    """真实 Redis 环境 + 每用例独立 conversation_id (免残留), 用后清理 key"""
    if not await _probe_redis():
        pytest.skip("Redis 不可用, 跳过 Lua 行为级测试")
    client = await get_redis_client()
    conn = await client.get_conn()
    conv_id = f"R:lua-test-{uuid.uuid4().hex[:8]}"
    key = f"webhook:session:{conv_id}"
    yield conn, conv_id, key
    await conn.delete(key)


class TestWebhookSessionLua:
    """webhook_session.lua 脚本行为 (经 execute_lua_script 全链路, 含懒加载)。"""

    async def test_miss_creates_mapping_returns_candidate(self, lua_env: Tuple[Redis, str, str]) -> None:
        """映射缺失: 建映射并返回候选 uuid, TTL=600s。"""
        conn, conv_id, key = lua_env
        result = await WebhookService().resolve_session(conv_id)

        assert result and isinstance(result, str)
        assert await conn.get(key) == result
        ttl = await conn.ttl(key)
        assert 0 < ttl <= _SESSION_TTL

    async def test_hit_refreshes_ttl_and_returns_existing(self, lua_env: Tuple[Redis, str, str]) -> None:
        """映射命中: 返回既有值且 TTL 重置回 600s (接入侧续期)。"""
        conn, conv_id, key = lua_env
        await conn.set(key, "existing-session-id", ex=10)  # 预置残 TTL=10s 验证续期

        result = await WebhookService().resolve_session(conv_id)

        assert result == "existing-session-id"
        ttl = await conn.ttl(key)
        assert _SESSION_TTL - 10 <= ttl <= _SESSION_TTL  # 已从 10s 续回 ~600s

    async def test_expired_mapping_not_resurrected(self, lua_env: Tuple[Redis, str, str]) -> None:
        """映射过期 (key 不存在): 解析返回全新 uuid, 旧值不复活。"""
        conn, conv_id, key = lua_env
        await conn.set(key, "stale-session-id", ex=1)
        await conn.delete(key)  # 模拟 TTL 到期 (key 缺失等价态)

        result = await WebhookService().resolve_session(conv_id)

        assert result != "stale-session-id"
        assert await conn.get(key) == result

    async def test_concurrent_resolve_converges_single_session(self, lua_env: Tuple[Redis, str, str]) -> None:
        """并发首条消息: 全部请求收敛为同一 session_id (Lua 串行化, 不裂会话)。"""
        conn, conv_id, key = lua_env
        results = await asyncio.gather(*[WebhookService().resolve_session(conv_id) for _ in range(8)])

        assert len(set(results)) == 1
        assert await conn.get(key) == results[0]
