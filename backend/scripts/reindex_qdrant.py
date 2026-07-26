#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reindex_qdrant.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: 从 PG 全量重建 Qdrant dense 向量 (幂等可重复执行, 全异步)

"""
Qdrant 向量重建运维脚本

从 PostgreSQL 读取所有已启用 (status=1) 且未逻辑删除 (is_deleted=0) 的知识记录,
逐批向量化并 upsert 到 Qdrant, 最后打印数量对比用于一致性校验。

使用方式:
    .. code-block:: bash

        cd backend
        uv run python scripts/reindex_qdrant.py
"""

import asyncio
import sys
from typing import Any, Dict, List

from qdrant_client.models import PointStruct
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.qdrant import get_qdrant_client
from app.models.knowledge import Knowledge
from app.services.embedding_service import embed_texts

# 每批处理条数
_BATCH_SIZE = 100


async def main() -> None:
    """
    从 PG 全量重建 Qdrant dense 向量

    流程:
        1. 分批查询 Knowledge (status=1, is_deleted=0)
        2. 每批 await embed_texts 生成向量
        3. 构造 PointStruct (payload 6 字段与 execute_import 对齐)
        4. await qc.upsert 写入
        5. 打印 PG 行数 vs Qdrant 点数, 不一致时告警

    :return: None
    :rtype: None
    """
    # ── 1. 查询 PG ────────────────────────────────────────
    all_records: List[Knowledge] = []

    async with AsyncSessionLocal() as db:
        count_stmt = select(Knowledge).where(
            Knowledge.status == 1,
            Knowledge.is_deleted == 0,
        )
        total_result = await db.execute(count_stmt)
        all_records = list(total_result.scalars().all())

    total = len(all_records)
    if total == 0:
        print("[reindex] PG 中无可用知识记录, 跳过重建。")
        await _print_consistency(total)
        return

    print(f"[reindex] PG 待重建记录数: {total}")

    # ── 2. 分批向量化 + upsert ─────────────────────────────
    qc = await get_qdrant_client()
    processed = 0

    for offset in range(0, total, _BATCH_SIZE):
        batch = all_records[offset : offset + _BATCH_SIZE]
        texts = [r.original_text for r in batch]

        # 向量化
        try:
            vectors = await embed_texts(texts)
        except Exception as exc:
            print(
                f"[reindex] 向量化失败 (batch offset={offset}): {exc}",
                file=sys.stderr,
            )
            raise

        # 构造 PointStruct
        points: List[PointStruct] = []
        for record, vec in zip(batch, vectors, strict=True):
            payload: Dict[str, Any] = {
                "knowledge_id": record.id,
                "knowledge_base_id": record.knowledge_base_id,
                "file_name": record.file_name,
                "business_module": record.business_module or "",
                "status": record.status,
                "uploader": record.uploader,
            }
            point = PointStruct(
                id=record.id,
                vector=vec,  # 纯 dense unnamed vector
                payload=payload,
            )
            points.append(point)

        # upsert (幂等)
        await qc.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=points,
        )

        processed += len(batch)
        print(f"[reindex] 已处理 {processed}/{total}")

    # ── 3. 一致性校验 ──────────────────────────────────────
    await _print_consistency(total)


async def _print_consistency(pg_count: int) -> None:
    """
    打印 PG 行数 vs Qdrant 点数对比, 不一致时输出告警

    :param pg_count: PG 查询到的记录总数
    :type pg_count: int
    :return: None
    :rtype: None
    """
    collection_name = settings.QDRANT_COLLECTION
    try:
        qc = await get_qdrant_client()
        qdrant_count = (await qc.count(collection_name=collection_name)).count
    except Exception as exc:
        print(
            f"[reindex] 无法查询 Qdrant count: {exc}",
            file=sys.stderr,
        )
        return

    print(f"[reindex] 一致性校验: PG={pg_count}, Qdrant={qdrant_count}")
    if pg_count != qdrant_count:
        print(
            f"[reindex] ⚠️  数量不匹配! PG={pg_count} vs Qdrant={qdrant_count}",
            file=sys.stderr,
        )
    else:
        print("[reindex] 数量一致, 重建完成。")


if __name__ == "__main__":
    asyncio.run(main())
