#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: qdrant.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: Qdrant 客户端单例与 collection 初始化

from functools import lru_cache

from qdrant_client import QdrantClient as _QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import Distance, VectorParams

from app.core.config import settings


@lru_cache
def get_qdrant_client() -> _QdrantClient:
    """
    获取全局唯一的 Qdrant 客户端 (同步客户端, 在 threadpool 中使用)
    使用 lru_cache 实现单例, Settings 也是 cached, 所以进程内只构造一次
    :return: Qdrant 客户端实例
    :rtype: _QdrantClient
    """
    client = _QdrantClient(
        url=settings.QDRANT_URL,
        api_key=settings.QDRANT_API_KEY if settings.QDRANT_API_KEY else None,
    )
    _ensure_collection(client)
    return client


def _ensure_collection(client: _QdrantClient) -> None:
    """
    确保目标 collection 存在, 不存在则创建
    :param client: Qdrant 客户端
    :type client: _QdrantClient
    :return: None
    :rtype: None
    """
    collection_name = settings.QDRANT_COLLECTION
    try:
        collections = client.get_collections().collections
        exists = any(c.name == collection_name for c in collections)
        if not exists:
            client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=settings.EMBEDDING_DIMENSIONS,
                    distance=Distance.COSINE,
                ),
            )
    except UnexpectedResponse:
        # 如果 collection 已存在但元信息查询失败 (例如并发创建), 忽略
        pass


qdrant_client = get_qdrant_client()
