#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: qdrant.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: Qdrant 异步客户端单例与 collection 初始化 (纯 dense; 首次使用时在事件循环内懒初始化)

import asyncio
from typing import Optional

from qdrant_client import AsyncQdrantClient as _AsyncQdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import Distance, VectorParams

from app.core.config import settings

# 模块级单例与初始化锁 (首次 await get_qdrant_client() 时在事件循环内构造)
_qdrant_client: Optional[_AsyncQdrantClient] = None
_qdrant_lock: Optional[asyncio.Lock] = None


async def get_qdrant_client() -> _AsyncQdrantClient:
    """
    返回进程级唯一的 AsyncQdrantClient 单例, 首次调用在事件循环内构造并校验 collection
    :return: AsyncQdrantClient 客户端单例
    :rtype: _AsyncQdrantClient
    """
    global _qdrant_client, _qdrant_lock
    if _qdrant_client is not None:
        return _qdrant_client
    # 锁惰性创建: 绑定首个使用它的事件循环 (避免模块级 Lock 跨循环 RuntimeError, 见 reset_qdrant_client_for_test)
    if _qdrant_lock is None:
        _qdrant_lock = asyncio.Lock()
    async with _qdrant_lock:
        # 双检: 持锁后再确认, 避免并发重复构造
        if _qdrant_client is not None:
            return _qdrant_client
        client = _AsyncQdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY if settings.QDRANT_API_KEY else None,
        )
        await _ensure_collection(client)
        _qdrant_client = client
        return _qdrant_client


async def _ensure_collection(client: _AsyncQdrantClient) -> None:
    """
    确保目标 collection 存在, 不存在则创建 (纯 dense, unnamed vector)
    :param client: AsyncQdrant 客户端
    :type client: _AsyncQdrantClient
    :return: None
    :rtype: None
    """
    collection_name = settings.QDRANT_COLLECTION
    try:
        collections = (await client.get_collections()).collections
        exists = any(c.name == collection_name for c in collections)
        if not exists:
            await client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=settings.EMBEDDING_DIMENSIONS,
                    distance=Distance.COSINE,
                ),
            )
    except UnexpectedResponse:
        # 如果 collection 已存在但元信息查询失败 (例如并发创建), 忽略
        pass


async def reset_qdrant_client_for_test() -> None:
    """
    重置模块级单例 (仅测试用: 便于用例间隔离, 生产代码禁止调用)
    :return: None
    :rtype: None
    """
    global _qdrant_client, _qdrant_lock
    _qdrant_client = None
    _qdrant_lock = None
