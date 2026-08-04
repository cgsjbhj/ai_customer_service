#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_qdrant.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: QdrantClient 单例单测 — 单例复用 / 双检锁并发 / reset 清理 / 重试行为
#
# 覆盖:
#   get_qdrant_client 首次调用触发 _init_client
#   第二次调用复用单例 (不重复初始化)
#   并发 gather 双检锁保证只初始化一次
#   reset_qdrant_client_for_test 清空单例, 下次重新初始化
#   初始化重试 (前 N 次失败后成功)
#   Collection 异常处理 (透传连接错误, 吞并发冲突)

import asyncio
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from qdrant_client.http.exceptions import UnexpectedResponse

from app.core import qdrant as qdrant_module
from app.core.qdrant import QdrantClient


@pytest.fixture(autouse=True)
def _reset_qdrant_singleton() -> Iterator[None]:
    """每个用例前后重置 QdrantClient 单例, 保证用例隔离"""
    QdrantClient._instance = None
    yield
    QdrantClient._instance = None


class TestQdrantClientSingleton:
    """get_qdrant_client 单例 + 双检锁 + reset 行为"""

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_first_call_initializes_client(self, mock_async_qc: MagicMock) -> None:
        """首次调用: 初始化 _client 并校验 collection"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(return_value=MagicMock(collections=[]))
        mock_async_qc.return_value = mock_client

        client = await qdrant_module.get_qdrant_client()

        assert isinstance(client, QdrantClient)
        assert client._client is mock_client
        mock_async_qc.assert_called_once()

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_second_call_reuses_singleton(self, mock_async_qc: MagicMock) -> None:
        """第二次调用: 复用单例, 不重复初始化"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(return_value=MagicMock(collections=[]))
        mock_async_qc.return_value = mock_client

        first = await qdrant_module.get_qdrant_client()
        second = await qdrant_module.get_qdrant_client()

        assert first is second
        assert mock_async_qc.call_count == 1

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_concurrent_calls_init_once(self, mock_async_qc: MagicMock) -> None:
        """并发调用: 双检锁保证 _AsyncQdrantClient 只构造一次"""

        async def slow_get_collections() -> MagicMock:
            await asyncio.sleep(0.02)
            return MagicMock(collections=[])

        def _make_client(**kw: object) -> AsyncMock:
            client = AsyncMock()
            client.get_collections = AsyncMock(side_effect=slow_get_collections)
            return client

        mock_async_qc.side_effect = _make_client

        results = await asyncio.gather(
            qdrant_module.get_qdrant_client(),
            qdrant_module.get_qdrant_client(),
            qdrant_module.get_qdrant_client(),
        )

        assert mock_async_qc.call_count == 1, "并发下应只构造一次 (双检锁)"
        assert len({id(r) for r in results}) == 1, "三个协程应拿到同一实例"

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_reset_clears_singleton(self, mock_async_qc: MagicMock) -> None:
        """reset 清空单例, 下次调用重新初始化"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(return_value=MagicMock(collections=[]))
        mock_async_qc.return_value = mock_client

        first = await qdrant_module.get_qdrant_client()
        assert QdrantClient._instance is not None

        await qdrant_module.reset_qdrant_client_for_test()
        assert QdrantClient._instance is None

        second = await qdrant_module.get_qdrant_client()
        assert first is not second, "reset 后应创建新实例"
        assert mock_async_qc.call_count == 2, "reset 后应重新构造客户端"


class TestQdrantClientRetry:
    """初始化重试行为"""

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_init_retries_on_connect_error(self, mock_async_qc: MagicMock) -> None:
        """前 2 次连接失败, 第 3 次成功"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(
            side_effect=[
                httpx.ConnectError("connection refused"),
                httpx.ConnectError("connection refused"),
                MagicMock(collections=[]),
            ]
        )
        mock_async_qc.return_value = mock_client

        qc = QdrantClient()
        client = await qc._init_client()

        assert client is mock_client
        assert mock_async_qc.call_count == 3
        assert mock_client.get_collections.await_count == 3

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_init_raises_after_max_retries(self, mock_async_qc: MagicMock) -> None:
        """5 次全部失败后抛出异常, _client 保持 None"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        mock_async_qc.return_value = mock_client

        qc = QdrantClient()
        with pytest.raises(httpx.ConnectError):
            await qc._init_client()

        assert qc._client is None, "全部失败后 _client 应为 None, 允许下次重试"
        assert mock_async_qc.call_count == 5

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_init_retries_on_unexpected_response_5xx(self, mock_async_qc: MagicMock) -> None:
        """Qdrant 返回 503 时重试"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(
            side_effect=[
                UnexpectedResponse(
                    status_code=503,
                    reason_phrase="Service Unavailable",
                    content=b"",
                    headers={},
                ),
                MagicMock(collections=[]),
            ]
        )
        mock_async_qc.return_value = mock_client

        qc = QdrantClient()
        client = await qc._init_client()

        assert client is mock_client
        assert mock_async_qc.call_count == 2


class TestQdrantClientEnsureCollection:
    """_ensure_collection 异常处理"""

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_get_collections_failure_propagates(self, mock_async_qc: MagicMock) -> None:
        """get_collections 连接失败时异常透传 (不静默吞掉)"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        mock_async_qc.return_value = mock_client

        qc = QdrantClient()
        with pytest.raises(httpx.ConnectError):
            await qc._init_client()

    @patch("app.core.qdrant._AsyncQdrantClient")
    async def test_create_collection_conflict_suppressed(self, mock_async_qc: MagicMock) -> None:
        """create_collection 并发冲突静默忽略"""
        mock_client = AsyncMock()
        mock_client.get_collections = AsyncMock(return_value=MagicMock(collections=[]))
        mock_client.create_collection = AsyncMock(
            side_effect=UnexpectedResponse(
                status_code=409,
                reason_phrase="Conflict",
                content=b"",
                headers={},
            )
        )
        mock_async_qc.return_value = mock_client

        qc = QdrantClient()
        client = await qc._init_client()

        assert client is mock_client
        mock_client.create_collection.assert_awaited_once()
