#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: embedding_service.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 向量化服务 (调用阿里百炼 text-embedding-v3, OpenAI 兼容异步接口)

from typing import List

from openai import AsyncOpenAI

from app.core.config import settings

# 模块级 AsyncOpenAI 单例 (复用 httpx.AsyncClient 连接池, 进程内只构造一次)
_embedding_client: AsyncOpenAI = AsyncOpenAI(
    api_key=settings.EMBEDDING_API_KEY,
    base_url=settings.EMBEDDING_BASE_URL,
)


def get_embedding_client() -> AsyncOpenAI:
    """
    返回进程级唯一的 AsyncOpenAI 客户端, 指向阿里百炼 Embedding API
    :return: AsyncOpenAI 客户端单例
    :rtype: AsyncOpenAI
    """
    return _embedding_client


# 阿里百炼 text-embedding-v3 单次请求 batch 上限 (超出返回 400 InvalidParameter)
_EMBEDDING_BATCH_SIZE: int = 10


async def embed_texts(texts: List[str]) -> List[List[float]]:
    """
    将文本列表批量向量化, 自动按 _EMBEDDING_BATCH_SIZE 分批以规避阿里百炼单次 batch 上限
    :param texts: 待向量化的文本列表
    :type texts: List[str]
    :return: 向量列表, 顺序与入参一致, 每个向量维度为 EMBEDDING_DIMENSIONS
    :rtype: List[List[float]]
    :raises Exception: API 调用失败时抛出
    """
    if not texts:
        return []

    client = get_embedding_client()
    vectors: List[List[float]] = []
    for start in range(0, len(texts), _EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + _EMBEDDING_BATCH_SIZE]
        response = await client.embeddings.create(
            model=settings.EMBEDDING_MODEL,
            input=batch,
            dimensions=settings.EMBEDDING_DIMENSIONS,
            encoding_format="float",
        )
        # 按 input 顺序排列并累加
        sorted_result = sorted(response.data, key=lambda x: x.index)
        vectors.extend(item.embedding for item in sorted_result)
    return vectors


async def embed_text(text: str) -> List[float]:
    """
    将单条文本向量化
    :param text: 待向量化的文本
    :type text: str
    :return: 向量
    :rtype: List[float]
    """
    results = await embed_texts([text])
    return results[0] if results else []
