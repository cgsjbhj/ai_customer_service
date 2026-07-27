#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: retrieval_service.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: RAG 混合检索服务 — Qdrant dense 语义路 + PG jieba 词级 ILIKE 关键词路, 自实现加权融合
#
# 增强对PG的空值防护和日志记录

import asyncio
from typing import Any, Dict, List, Tuple

from qdrant_client.models import FieldCondition, Filter, MatchValue
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.qdrant import get_qdrant_client
from app.models.knowledge import Knowledge
from app.repositories.knowledge import KnowledgeRepository
from app.services.embedding_service import embed_text
from app.services.tokenizer import tokenize
from utils.logger_setup import logger


def _minmax_normalize(scores: List[float]) -> List[float]:
    """Min-max 归一化到 [0,1].

    空列表返回 []；max==min（含单元素）返回 [1.0]*len。
    禁止除零。

    :param scores: 原始分数列表
    :type scores: List[float]
    :return: 归一化后的分数列表
    :rtype: List[float]
    """
    if not scores:
        return []
    min_s = min(scores)
    max_s = max(scores)
    if max_s == min_s:
        return [1.0] * len(scores)
    return [(s - min_s) / (max_s - min_s) for s in scores]


def fuse(
    dense_hits: List[Tuple[int, float]],
    keyword_hits: List[Tuple[int, float]],
) -> List[Tuple[int, float]]:
    """加权融合 dense 与 keyword 两路检索结果.

    各路经 _minmax_normalize 归一化到 [0,1]，加权累加到 dict，
    过滤 score < RAG_SCORE_THRESHOLD，降序取 RAG_TOP_K。

    :param dense_hits: dense 路命中 [(id, score), ...]
    :type dense_hits: List[Tuple[int, float]]
    :param keyword_hits: keyword 路命中 [(id, score), ...]
    :type keyword_hits: List[Tuple[int, float]]
    :return: 融合后的 [(id, score), ...] 按 score 降序
    :rtype: List[Tuple[int, float]]
    """
    dense_scores = [s for _, s in dense_hits]
    keyword_scores = [s for _, s in keyword_hits]

    norm_dense = _minmax_normalize(dense_scores)
    norm_keyword = _minmax_normalize(keyword_scores)

    fused_map: Dict[int, float] = {}
    for (hit_id, _), norm in zip(dense_hits, norm_dense, strict=False):
        fused_map[hit_id] = fused_map.get(hit_id, 0.0) + settings.RAG_DENSE_WEIGHT * norm
    for (hit_id, _), norm in zip(keyword_hits, norm_keyword, strict=False):
        fused_map[hit_id] = fused_map.get(hit_id, 0.0) + settings.RAG_KEYWORD_WEIGHT * norm

    result = [(hit_id, score) for hit_id, score in fused_map.items() if score >= settings.RAG_SCORE_THRESHOLD]
    result.sort(key=lambda x: -x[1])
    return result[: settings.RAG_TOP_K]


async def dense_search(query_vec: List[float], limit: int) -> List[Tuple[int, float]]:
    """Qdrant dense 向量语义检索.

    异步调用 AsyncQdrantClient.query_points，过滤 status=1（启用）。

    :param query_vec: query 向量
    :type query_vec: List[float]
    :param limit: 返回条数
    :type limit: int
    :return: [(id, score), ...]
    :rtype: List[Tuple[int, float]]
    """
    query_filter = Filter(
        must=[
            FieldCondition(key="status", match=MatchValue(value=1)),
        ],
    )
    qc = await get_qdrant_client()
    result = await qc.query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=query_vec,
        query_filter=query_filter,
        limit=limit,
    )
    return [(point.id, point.score) for point in result.points]


async def keyword_search(
    db: AsyncSession,
    query: str,
    limit: int,
) -> List[Tuple[int, float]]:
    """PG jieba 词级 ILIKE 关键词检索.

    tokenize(query) 分词后，对每个 token 在 question/original_text 上 OR ILIKE，
    Python 层按命中 token 比例打分。

    :param db: 数据库 session
    :type db: AsyncSession
    :param query: 用户 query（原始文本）
    :type query: str
    :param limit: 返回条数
    :type limit: int
    :return: [(id, score), ...] 按 score 降序
    :rtype: List[Tuple[int, float]]
    """
    tokens = tokenize(query)
    if not tokens:
        return []

    conditions = [Knowledge.question.ilike(f"%{t}%") | Knowledge.original_text.ilike(f"%{t}%") for t in tokens]
    stmt = (
        select(Knowledge.id, Knowledge.question, Knowledge.original_text)
        .where(Knowledge.status == 1, or_(*conditions))
        .limit(limit)
    )
    rows_result = await db.execute(stmt)
    rows = rows_result.all()

    # tokens 已在上方非空判断通过，len(tokens) 恒 > 0
    scored: List[Tuple[int, float]] = []
    for row in rows:
        hit_count = sum(1 for t in tokens if t in (row.question or "") or t in (row.original_text or ""))
        score = hit_count / len(tokens)
        scored.append((row.id, score))

    scored.sort(key=lambda x: -x[1])
    return scored[:limit]


async def _increment_recall_async(ids: List[int]) -> None:
    """异步回写 recall_count（独立 session，失败仅记日志，不阻塞返回）。

    :param ids: 命中的知识库记录 id 列表
    :type ids: List[int]
    :return: None
    :rtype: None
    """
    if not ids:
        return
    try:
        async with AsyncSessionLocal() as db2:
            repo = KnowledgeRepository(db2)
            await repo.increment_recall(ids)
            await db2.commit()
    except Exception:
        logger.exception("Failed to increment recall count for ids: {}", ids)


async def hybrid_search(
    db: AsyncSession,
    query: str,
) -> List[Dict[str, Any]]:
    """混合检索编排入口.

    dense 语义路 + keyword 关键词路 -> 归一化加权融合 -> 回查 PG 文本
    -> 悬空 point 防御（batch_get_active_by_ids 返回 None 则跳过）
    -> 异步回写 recall_count -> 返回 context 列表。

    :param db: 数据库 session
    :type db: AsyncSession
    :param query: 用户 query
    :type query: str
    :return: context 列表，每项 {question, answer, score}，最多 top3
    :rtype: List[Dict[str, Any]]
    """
    query_vec = await embed_text(query)
    dense_hits = await dense_search(query_vec, settings.RAG_CANDIDATE_LIMIT)
    keyword_hits = await keyword_search(db, query, settings.RAG_CANDIDATE_LIMIT)

    fused = fuse(dense_hits, keyword_hits)
    if not fused:
        return []

    ids = [hit_id for hit_id, _ in fused]
    records = await KnowledgeRepository(db).batch_get_active_by_ids(ids)
    rec_map: Dict[int, Knowledge] = {r.id: r for r in records}

    result: List[Dict[str, Any]] = []
    valid_ids: List[int] = []
    for hit_id, score in fused:
        record = rec_map.get(hit_id)
        if record is None:
            continue
        result.append(
            {
                "question": record.question,
                "answer": record.answer,
                "score": score,
            }
        )
        valid_ids.append(hit_id)

    if valid_ids:
        asyncio.create_task(_increment_recall_async(valid_ids))

    return result
