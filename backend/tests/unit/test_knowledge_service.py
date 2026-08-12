#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 知识库业务层单测 — execute_import 写溯源+ref_count 累加; delete_knowledge 联动递减与归零清理

import time
from typing import Any, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.file_record import FileRecord
from app.models.knowledge import Knowledge
from app.repositories.file_record_repository import FileRecordRepository
from app.repositories.knowledge import KnowledgeRepository
from app.services.knowledge_service import delete_knowledge, execute_import
from app.services.knowledge_strategies.base import ChunkResult


class _FakeSessionCtx:
    """将 execute_import 内部的 AsyncSessionLocal() 重定向到测试 db_session"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def __aenter__(self) -> AsyncSession:
        return self.session

    async def __aexit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> bool:
        return False


class _FakeStrategy:
    """固定返回单个 FAQ chunk 的假策略"""

    def load_and_split(self, content: bytes, file_name: str):
        return [
            ChunkResult(
                text="Q1\nA1",
                line_number=1,
                metadata={"question": "Q1", "answer": "A1"},
            )
        ]


async def _create_file_record(db_session: AsyncSession, ref_count: int = 0, md5: Optional[str] = None) -> FileRecord:
    record = FileRecord(
        uploader="tester",
        file_name="faq.txt",
        file_size_kb=1,
        file_md5=md5 or "file-md5-unique",
        ref_count=ref_count,
        file_key="ai-customer-service/knowledge/2026-08-03/faq.txt",
        download_url="https://bucket.cos.ap-guangzhou.myqcloud.com/ai-customer-service/knowledge/2026-08-03/faq.txt",
        upload_source=1,
        upload_status=3,
        file_type="txt",
        business_module="knowledge",
    )
    db_session.add(record)
    await db_session.flush()
    return record


async def _create_knowledge(
    db_session: AsyncSession,
    file_record_id: Optional[int],
    file_md5: str = "content-md5-1",
) -> Knowledge:
    now_ms = int(time.time() * 1000)
    record = Knowledge(
        file_record_id=file_record_id,
        file_name="faq.txt",
        line_number=1,
        uploader="tester",
        upload_time=now_ms,
        last_modified_time=now_ms,
        upload_source=1,
        file_type="txt",
        knowledge_base_id="base-1",
        content_md5=file_md5,
        business_module="",
        status=1,
        original_text="Q1\nA1",
        answer="A1",
        question="Q1",
        content_size=5,
        recall_count=0,
        hotness=0,
    )
    db_session.add(record)
    await db_session.flush()
    return record


@pytest.mark.usefixtures("db_session")
class TestExecuteImport:
    """execute_import: COS 下载 + 写 Knowledge 溯源 + 同事务 ref_count 累加"""

    async def test_success_increments_ref_and_writes_file_record_id(self, db_session: AsyncSession) -> None:
        fr = await _create_file_record(db_session, ref_count=0)
        uploader = MagicMock()
        uploader.download_bytes = AsyncMock(return_value=b"Q1\nA1")
        strategy = _FakeStrategy()
        qc = MagicMock()
        qc.upsert = AsyncMock()

        with (
            patch(
                "app.services.knowledge_service.AsyncSessionLocal",
                return_value=_FakeSessionCtx(db_session),
            ),
            patch("app.services.knowledge_service.get_cos_uploader", return_value=uploader),
            patch("app.services.knowledge_service.get_strategy", return_value=strategy),
            patch(
                "app.services.knowledge_service.embed_texts",
                AsyncMock(return_value=[[0.1, 0.2]]),
            ),
            patch(
                "app.services.knowledge_service.get_qdrant_client",
                AsyncMock(return_value=qc),
            ),
        ):
            result = await execute_import(
                cos_key="ai-customer-service/knowledge/2026-08-03/faq.txt",
                file_record_id=fr.id,
                file_name="faq.txt",
                uploader="tester",
                knowledge_base_id="base-1",
                business_module="",
            )

        assert result.success == 1
        # Knowledge 写入且携带 file_record_id (按 file_record_id 过滤, 不受既有库数据影响)
        rows = (await db_session.execute(select(Knowledge).where(Knowledge.file_record_id == fr.id))).scalars().all()
        assert len(rows) == 1
        assert rows[0].file_record_id == fr.id
        # ref_count 同事务累加
        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 1
        # qdrant 已 upsert
        qc.upsert.assert_awaited_once()

    async def test_empty_content_returns_zero_and_no_ref_change(self, db_session: AsyncSession) -> None:
        fr = await _create_file_record(db_session, ref_count=0)
        uploader = MagicMock()
        uploader.download_bytes = AsyncMock(return_value=b"")

        with (
            patch("app.services.knowledge_service.get_cos_uploader", return_value=uploader),
        ):
            result = await execute_import(
                cos_key="k",
                file_record_id=fr.id,
                file_name="empty.txt",
                uploader="tester",
                knowledge_base_id="base-1",
            )

        assert result.total == 0
        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 0


@pytest.mark.usefixtures("db_session")
class TestDeleteKnowledgeRefLink:
    """delete_knowledge: 物理删 + 同事务 ref_count 递减 + 事务外归零清理"""

    async def test_delete_last_reference_triggers_cleanup(self, db_session: AsyncSession) -> None:
        fr = await _create_file_record(db_session, ref_count=1)
        knowledge = await _create_knowledge(db_session, file_record_id=fr.id)
        qc = MagicMock()
        qc.delete = AsyncMock()

        with (
            patch("app.services.knowledge_service.cleanup_if_zero", AsyncMock()) as mock_cleanup,
            patch(
                "app.services.knowledge_service.get_qdrant_client",
                AsyncMock(return_value=qc),
            ),
        ):
            await delete_knowledge(db_session, knowledge.id)

        # 物理删生效
        assert await KnowledgeRepository(db_session).get_active_by_id(knowledge.id) is None
        # ref_count 递减到 0
        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 0
        # 事务外触发归零清理
        mock_cleanup.assert_awaited_once_with(db_session, fr.id)
        qc.delete.assert_awaited_once()

    async def test_delete_not_last_reference_skips_cleanup(self, db_session: AsyncSession) -> None:
        fr = await _create_file_record(db_session, ref_count=2)
        knowledge = await _create_knowledge(db_session, file_record_id=fr.id)
        qc = MagicMock()
        qc.delete = AsyncMock()

        with (
            patch("app.services.knowledge_service.cleanup_if_zero", AsyncMock()) as mock_cleanup,
            patch(
                "app.services.knowledge_service.get_qdrant_client",
                AsyncMock(return_value=qc),
            ),
        ):
            await delete_knowledge(db_session, knowledge.id)

        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 1
        mock_cleanup.assert_not_awaited()

    async def test_delete_null_file_record_skips_linkage(self, db_session: AsyncSession) -> None:
        # 历史数据: file_record_id 为 NULL, 跳过联动
        knowledge = await _create_knowledge(db_session, file_record_id=None)
        qc = MagicMock()
        qc.delete = AsyncMock()

        with (
            patch("app.services.knowledge_service.cleanup_if_zero", AsyncMock()) as mock_cleanup,
            patch(
                "app.services.knowledge_service.get_qdrant_client",
                AsyncMock(return_value=qc),
            ),
        ):
            await delete_knowledge(db_session, knowledge.id)

        assert await KnowledgeRepository(db_session).get_active_by_id(knowledge.id) is None
        mock_cleanup.assert_not_awaited()
