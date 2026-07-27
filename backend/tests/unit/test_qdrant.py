#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_qdrant.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: AsyncQdrantClient 懒初始化单测 — 验证懒构造/双检锁并发/reset 清理/跨事件循环安全
#
# 覆盖:
#   get_qdrant_client 首次调用构造 client + ensure_collection
#   第二次调用复用单例 (不重复构造)
#   并发 gather 双检锁保证只构造一次
#   reset_qdrant_client_for_test 清空 client + lock, 下次重新构造 (含跨事件循环安全)

import asyncio
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core import qdrant as qdrant_module


@pytest.fixture(autouse=True)
def _reset_qdrant_singleton() -> Iterator[None]:
    """
    每个用例前后重置模块级单例 + 锁, 保证用例隔离
    (锁随单例一起清空, 下个用例在新事件循环内重建, 避免跨循环 RuntimeError)

    :return: None
    :rtype: Iterator[None]
    """
    qdrant_module._qdrant_client = None
    qdrant_module._qdrant_lock = None
    yield
    qdrant_module._qdrant_client = None
    qdrant_module._qdrant_lock = None


class TestGetQdrantClient:
    """get_qdrant_client 懒初始化 + 双检锁 + reset 行为"""

    @patch("app.core.qdrant._AsyncQdrantClient")
    @patch("app.core.qdrant._ensure_collection", new_callable=AsyncMock)
    async def test_first_call_constructs_and_ensures_collection(
        self, mock_ensure: AsyncMock, mock_client_cls: MagicMock
    ) -> None:
        """首次调用: 构造 client + 调用 _ensure_collection, 锁惰性创建"""
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        client = await qdrant_module.get_qdrant_client()

        assert client is mock_client
        mock_client_cls.assert_called_once()
        mock_ensure.assert_awaited_once_with(mock_client)
        # 锁在首次调用时惰性创建 (非模块级)
        assert qdrant_module._qdrant_lock is not None

    @patch("app.core.qdrant._ensure_collection", new_callable=AsyncMock)
    async def test_second_call_reuses_singleton(self, mock_ensure: AsyncMock) -> None:
        """第二次调用: 复用单例, 不重复构造, 不再 ensure_collection"""
        with patch("app.core.qdrant._AsyncQdrantClient") as mock_client_cls:
            first = await qdrant_module.get_qdrant_client()
            second = await qdrant_module.get_qdrant_client()

        assert first is second
        assert mock_client_cls.call_count == 1
        assert mock_ensure.await_count == 1

    @patch("app.core.qdrant._ensure_collection", new_callable=AsyncMock)
    async def test_concurrent_calls_construct_once(self, mock_ensure: AsyncMock) -> None:
        """并发调用: 双检锁保证 _AsyncQdrantClient 只构造一次, 三个协程拿同一实例"""

        async def slow_ensure(_client: Any) -> None:
            """
            模拟 collection 初始化耗时, 放大并发竞态窗口

            :param _client: mock 客户端 (未使用)
            :type _client: Any
            :return: None
            :rtype: None
            """
            await asyncio.sleep(0.02)

        mock_ensure.side_effect = slow_ensure

        with patch("app.core.qdrant._AsyncQdrantClient") as mock_client_cls:
            # side_effect 每次返回新实例: 若双检锁失效 (构造多次), results 会出现多个不同实例
            mock_client_cls.side_effect = lambda **kwargs: MagicMock()
            results = await asyncio.gather(
                qdrant_module.get_qdrant_client(),
                qdrant_module.get_qdrant_client(),
                qdrant_module.get_qdrant_client(),
            )

        assert mock_client_cls.call_count == 1, "并发下应只构造一次 (双检锁)"
        assert len({id(r) for r in results}) == 1, "三个协程应拿到同一实例"

    @patch("app.core.qdrant._ensure_collection", new_callable=AsyncMock)
    async def test_reset_clears_singleton_and_lock(self, mock_ensure: AsyncMock) -> None:
        """reset 清空 client + lock, 下次调用重新构造 (锁被重建为新对象, 跨循环安全)"""
        with patch("app.core.qdrant._AsyncQdrantClient") as mock_client_cls:
            await qdrant_module.get_qdrant_client()
            assert qdrant_module._qdrant_client is not None
            assert qdrant_module._qdrant_lock is not None
            lock_before = qdrant_module._qdrant_lock

            await qdrant_module.reset_qdrant_client_for_test()
            assert qdrant_module._qdrant_client is None
            assert qdrant_module._qdrant_lock is None

            await qdrant_module.get_qdrant_client()
            assert mock_client_cls.call_count == 2, "reset 后应重新构造"
            assert qdrant_module._qdrant_lock is not lock_before, "锁应被重建为新对象"
