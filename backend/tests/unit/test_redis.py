#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_redis.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: Redis 核心函数单元测试 (直接测试 RedisClient 实例方法)

from unittest.mock import AsyncMock

import pytest

from app.core.redis import SEQ_CACHE_PREFIX, RedisClient


@pytest.fixture(autouse=True)
def _cleanup_redis_instances() -> None:
    """每个测试后清理 RedisClient 单例缓存, 避免跨测试污染"""
    yield
    RedisClient._instances.clear()


class TestGetSeqId:
    """RedisClient.get_seq_id — 原子递增会话消息序号"""

    async def test_cache_hit_returns_incremented(self) -> None:
        """验证缓存命中时 INCR 返回 >1"""
        mock_conn = AsyncMock()
        mock_conn.incr = AsyncMock(return_value=5)  # 第 5 条消息
        mock_conn.expire = AsyncMock(return_value=True)
        client = RedisClient("test", 1, 91, "pwd")
        client._conn = mock_conn

        seq = await client.get_seq_id("session-001")
        assert seq == 5
        mock_conn.incr.assert_called_once_with(f"{SEQ_CACHE_PREFIX}session-001")
        mock_conn.expire.assert_called_once()

    async def test_cache_miss_with_db_data(self) -> None:
        """验证缓存未命中且 db_max_seq>0 时覆盖并递增"""
        mock_conn = AsyncMock()
        # INCR 第一次返回 1 (新 key), 第二次返回 db_max_seq+1
        mock_conn.incr = AsyncMock(side_effect=[1, 101])
        mock_conn.set = AsyncMock(return_value=True)
        mock_conn.expire = AsyncMock(return_value=True)
        client = RedisClient("test", 1, 92, "pwd")
        client._conn = mock_conn

        seq = await client.get_seq_id("session-002", db_max_seq=100)
        assert seq == 101
        assert mock_conn.incr.call_count == 2
        mock_conn.set.assert_called_once_with(f"{SEQ_CACHE_PREFIX}session-002", "100")

    async def test_cache_miss_without_db_data(self) -> None:
        """验证缓存未命中且 db_max_seq=0 时直接返回 1"""
        mock_conn = AsyncMock()
        mock_conn.incr = AsyncMock(return_value=1)
        mock_conn.expire = AsyncMock(return_value=True)
        client = RedisClient("test", 1, 93, "pwd")
        client._conn = mock_conn

        seq = await client.get_seq_id("session-003", db_max_seq=0)
        assert seq == 1
        # 只有一次 INCR, 没有 set (因为 seq==1 但 db_max_seq==0)
        mock_conn.incr.assert_called_once()


class TestClearSeqCache:
    """RedisClient.clear_seq_cache — 清除会话序号缓存"""

    async def test_clear_calls_delete(self) -> None:
        """验证清除缓存调用 Redis delete"""
        mock_conn = AsyncMock()
        mock_conn.delete = AsyncMock(return_value=True)
        client = RedisClient("test", 1, 94, "pwd")
        client._conn = mock_conn

        await client.clear_seq_cache("session-clear")
        mock_conn.delete.assert_called_once_with(f"{SEQ_CACHE_PREFIX}session-clear")
