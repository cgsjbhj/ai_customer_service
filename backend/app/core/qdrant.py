#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: qdrant.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: Qdrant 异步客户端单例封装 (参考 RedisClient 模式; 初始化重试 + 操作级重连)

import asyncio
import contextlib
import functools
import threading
from typing import Optional

import httpx
from qdrant_client import AsyncQdrantClient as _AsyncQdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import Distance, VectorParams

from app.core.config import settings
from utils.logger_setup import logger

# ---- 重试常量 ----
_INIT_MAX_RETRIES = 5
_INIT_BASE_DELAY = 2  # seconds, doubles each retry: 2, 4, 8, 16, 32
_OP_MAX_RETRIES = 3
_OP_RETRY_DELAY = 3  # seconds

# ---- 可重试异常类型 ----
_RETRYABLE_EXCEPTIONS = (
    httpx.ConnectError,
    httpx.TimeoutException,
    httpx.RemoteProtocolError,
)


def _reconnect_decorator(func):
    """Qdrant 操作级自动重连装饰器

    遇到连接异常或 5xx 服务端错误时自动重置客户端并重试,
    最多 _OP_MAX_RETRIES 次, 间隔 _OP_RETRY_DELAY 秒.
    """

    @functools.wraps(func)
    async def wrapper(self: "QdrantClient", *args, **kwargs):
        last_exc: Optional[Exception] = None
        for i in range(_OP_MAX_RETRIES + 1):
            try:
                if self._client is None:
                    await self._init_client()
                return await func(self, *args, **kwargs)
            except _RETRYABLE_EXCEPTIONS as e:
                last_exc = e
                if i == _OP_MAX_RETRIES:
                    logger.error(f"Qdrant 操作失败, 已达最大重试次数: {e}")
                    raise
                logger.warning(f"Qdrant 连接异常, 正在进行第 {i + 1} 次重试: {e}")
                self._client = None
                await asyncio.sleep(_OP_RETRY_DELAY)
            except UnexpectedResponse as e:
                if e.status_code is not None and e.status_code >= 500:
                    last_exc = e
                    if i == _OP_MAX_RETRIES:
                        logger.error(f"Qdrant 服务端错误 (5xx), 已达最大重试次数: {e}")
                        raise
                    logger.warning(f"Qdrant 服务端错误 (5xx), 正在进行第 {i + 1} 次重试: {e}")
                    self._client = None
                    await asyncio.sleep(_OP_RETRY_DELAY)
                else:
                    raise
        if last_exc is not None:
            raise last_exc

    return wrapper


class QdrantClient:
    """异步 Qdrant 客户端单例封装

    参考 RedisClient 模式:
    - __new__ + threading.Lock 控制进程级单例
    - asyncio.Lock 保护网络 I/O 初始化临界区
    - 操作级 _reconnect_decorator 自动重连

    用法:
        client = await get_qdrant_client()
        await client.upsert(collection_name=..., points=...)
    """

    _instance: Optional["QdrantClient"] = None
    _instance_lock = threading.Lock()

    def __new__(cls) -> "QdrantClient":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance

    def __init__(self) -> None:
        """初始化实例属性 (仅首次构造时执行)"""
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self._client: Optional[_AsyncQdrantClient] = None
        self._init_lock = asyncio.Lock()

    async def _init_client(self) -> _AsyncQdrantClient:
        """初始化 AsyncQdrantClient (异步锁保护, 指数退避重试)

        首次调用时在 asyncio.Lock 内创建连接并校验 collection;
        失败时指数退避重试 (2s → 4s → 8s → 16s → 32s), 最多 5 次.

        :return: 已连接的 AsyncQdrantClient
        :rtype: _AsyncQdrantClient
        :raises: 5 次重试全部失败后抛出最后一次异常
        """
        async with self._init_lock:
            # 双检: 持锁后再次确认, 避免并发重复初始化
            if self._client is not None:
                return self._client

            last_exc: Optional[Exception] = None
            for i in range(_INIT_MAX_RETRIES):
                try:
                    client = _AsyncQdrantClient(
                        url=settings.QDRANT_URL,
                        api_key=(settings.QDRANT_API_KEY if settings.QDRANT_API_KEY else None),
                    )
                    await self._ensure_collection(client)
                    self._client = client
                    logger.info(f"Qdrant 客户端初始化成功: url={settings.QDRANT_URL}")
                    return self._client
                except (*_RETRYABLE_EXCEPTIONS, UnexpectedResponse) as e:
                    last_exc = e
                    if i == _INIT_MAX_RETRIES - 1:
                        logger.error(f"Qdrant 客户端初始化失败, 已达最大重试次数 ({_INIT_MAX_RETRIES}): {e}")
                        raise
                    delay = _INIT_BASE_DELAY * (2**i)
                    logger.warning(f"Qdrant 客户端初始化失败 (第 {i + 1}/{_INIT_MAX_RETRIES} 次), {delay}s 后重试: {e}")
                    await asyncio.sleep(delay)

            if last_exc is not None:
                raise last_exc
            raise RuntimeError("Qdrant 客户端初始化失败: 未知错误")

    @staticmethod
    async def _ensure_collection(client: _AsyncQdrantClient) -> None:
        """确保目标 collection 存在

        仅在 create_collection 并发冲突时忽略异常, 其余异常透传.

        :param client: AsyncQdrant 客户端
        :type client: _AsyncQdrantClient
        """
        collection_name = settings.QDRANT_COLLECTION
        collections = (await client.get_collections()).collections
        exists = any(c.name == collection_name for c in collections)
        if not exists:
            with contextlib.suppress(UnexpectedResponse):
                await client.create_collection(
                    collection_name=collection_name,
                    vectors_config=VectorParams(
                        size=settings.EMBEDDING_DIMENSIONS,
                        distance=Distance.COSINE,
                    ),
                )

    # ---- 封装操作方法 (带自动重连, 签名透传 AsyncQdrantClient) ----

    @_reconnect_decorator
    async def upsert(self, **kwargs):
        """向量批量写入"""
        return await self._client.upsert(**kwargs)

    @_reconnect_decorator
    async def delete(self, **kwargs):
        """向量删除"""
        return await self._client.delete(**kwargs)

    @_reconnect_decorator
    async def query_points(self, **kwargs):
        """向量查询"""
        return await self._client.query_points(**kwargs)

    @_reconnect_decorator
    async def count(self, **kwargs):
        """向量计数"""
        return await self._client.count(**kwargs)

    @_reconnect_decorator
    async def set_payload(self, **kwargs):
        """更新 payload"""
        return await self._client.set_payload(**kwargs)

    @_reconnect_decorator
    async def get_collections(self):
        """获取 collection 列表"""
        return await self._client.get_collections()


# ---- 模块级入口 (保持向后兼容) ----


async def get_qdrant_client() -> QdrantClient:
    """获取 QdrantClient 单例 (首次调用触发初始化 + collection 校验)

    :return: QdrantClient 单例实例
    :rtype: QdrantClient
    """
    client = QdrantClient()
    if client._client is None:
        await client._init_client()
    return client


async def reset_qdrant_client_for_test() -> None:
    """重置模块级单例 (仅测试用, 便于用例间隔离)

    :return: None
    :rtype: None
    """
    QdrantClient._instance = None
