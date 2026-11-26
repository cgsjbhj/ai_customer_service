#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 知识库业务层单测 — execute_import 写溯源+ref_count 累加; delete_knowledge 联动递减与归零清理;
#        手工新增 QA (create_knowledge_qa) 同步双写+短锁临界区; 编辑 QA/纯文本双形态 (update_knowledge)

import hashlib
import time
import uuid
from typing import Any, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.redis import LOCK_DEFAULT_TTL, RedisClient
from app.models.file_record import FileRecord
from app.models.knowledge import Knowledge
from app.repositories.file_record_repository import FileRecordRepository
from app.repositories.knowledge import KnowledgeRepository
from app.schemas.knowledge import KnowledgeCreateRequest, KnowledgeUpdateRequest
from app.services.knowledge_service import (
    create_knowledge_qa,
    delete_knowledge,
    execute_import,
    update_knowledge,
)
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


# ── 手工新增/编辑 QA 共用测试辅助 ────────────────────────

_QDRANT_PAYLOAD_FIELDS = {"knowledge_id", "knowledge_base_id", "file_name", "business_module", "status", "uploader"}


def _qa_md5(text: str) -> str:
    """
    与 service 层同口径的拼接文本 MD5 (utf-8 编码 hexdigest)
    :param text: 拼接后的 original_text
    :type text: str
    :return: MD5 hex 字符串
    :rtype: str
    """
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _make_lock_client(
    acquire_return: Optional[str] = "token",
    events: Optional[List[str]] = None,
) -> RedisClient:
    """
    真实 RedisClient (唯一 host 规避单例) + mock 锁原语, 使 lock() 上下文管理器走真实逻辑

    :param acquire_return: acquire_lock 返回值 ("token"=抢占成功, None=冲突)
    :type acquire_return: Optional[str]
    :param events: 可选事件序列记录器, 依次记录 "acquire"/"release" (临界区顺序断言用)
    :type events: Optional[List[str]]
    :return: 锁原语已 mock 的 RedisClient 实例
    :rtype: RedisClient
    """
    client = RedisClient(host=f"test-{uuid.uuid4().hex}", port=6379, db=0, password="pw")

    async def _acquire(key: str, ttl: int = LOCK_DEFAULT_TTL) -> Optional[str]:
        if events is not None:
            events.append("acquire")
        return acquire_return

    async def _release(key: str, token: str) -> bool:
        if events is not None:
            events.append("release")
        return True

    client.acquire_lock = _acquire
    client.release_lock = _release
    return client


def _mock_qdrant() -> MagicMock:
    """
    构造 upsert 已 mock 的 Qdrant 客户端
    :return: qdrant 客户端 mock
    :rtype: MagicMock
    """
    qc = MagicMock()
    qc.upsert = AsyncMock()
    return qc


class TestKnowledgeCreateRequestSchema:
    """KnowledgeCreateRequest: 必填非空 + 长度上限边界 (spec 新增 400 场景的 schema 层)"""

    def test_boundary_lengths_accepted(self) -> None:
        """恰在上限 (question=500/answer=5000) 通过, 且 strip 归一化回写"""
        req = KnowledgeCreateRequest(question="问" * 500, answer="答" * 5000, knowledge_base_id=" kb-001 ")
        assert len(req.question) == 500
        assert len(req.answer) == 5000
        assert req.knowledge_base_id == "kb-001"

    def test_overlong_rejected(self) -> None:
        """超过上限 (question=501/answer=5001/knowledge_base_id 与 business_module 101) 抛业务异常, 提示「超长」"""
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问" * 501, answer="答", knowledge_base_id="kb-001")
        assert "超长" in exc_info.value.message
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问", answer="答" * 5001, knowledge_base_id="kb-001")
        assert "超长" in exc_info.value.message
        # 知识库 id 按模型 String(100) 列宽拦截, 业务码 1001 而非裸 DB 异常
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问", answer="答", knowledge_base_id="k" * 101)
        assert "超长" in exc_info.value.message
        assert "100" in exc_info.value.message
        # 业务模块名 (可选字段) 同样按列宽拦截
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问", answer="答", knowledge_base_id="kb-001", business_module="m" * 101)
        assert "超长" in exc_info.value.message

    def test_blank_rejected(self) -> None:
        """空串/纯空格拒绝, 提示含「不能为空」; question/answer/knowledge_base_id 三字段全覆盖"""
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="", answer="答", knowledge_base_id="kb-001")
        assert "不能为空" in exc_info.value.message
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="   ", answer="答", knowledge_base_id="kb-001")
        assert "不能为空" in exc_info.value.message
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问", answer="  ", knowledge_base_id="kb-001")
        assert "不能为空" in exc_info.value.message
        with pytest.raises(AppException) as exc_info:
            KnowledgeCreateRequest(question="问", answer="答", knowledge_base_id="")
        assert "不能为空" in exc_info.value.message


@pytest.mark.usefixtures("db_session")
class TestCreateKnowledgeQa:
    """create_knowledge_qa: 手工新增 QA 同步双写 + 短锁临界区 (spec「手工新增 QA 条目」)"""

    async def test_success_writes_manual_provenance_and_dual_write(self, db_session: AsyncSession) -> None:
        """成功: PG 溯源占位值/初始值正确 + embed 参数为拼接文本 + qdrant payload 6 字段不含原文"""
        qc = _mock_qdrant()
        embed_mock = AsyncMock(return_value=[[0.1, 0.2, 0.3]])
        req = KnowledgeCreateRequest(
            question="如何开发票",
            answer="进入订单详情点击开票",
            knowledge_base_id="kb-001",
            business_module="billing",
        )
        original_text = "如何开发票\n进入订单详情点击开票"

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            record = await create_knowledge_qa(db_session, req, uploader="tester")

        # 溯源占位值 (设计 D5) + 初始状态
        assert record.file_name == "手工录入"
        assert record.file_type == "qa"
        assert record.upload_source == 2
        assert record.file_record_id is None
        assert record.line_number == 0
        assert record.status == 1
        assert record.recall_count == 0
        assert record.hotness == 0
        # 拼接文本与指纹/长度
        assert record.original_text == original_text
        assert record.question == "如何开发票"
        assert record.answer == "进入订单详情点击开票"
        assert record.content_md5 == _qa_md5(original_text)
        assert record.content_size == len(original_text)
        assert record.knowledge_base_id == "kb-001"
        assert record.business_module == "billing"
        assert record.uploader == "tester"
        # flush 后已持有 PG 主键, 且行真实落库
        assert record.id is not None
        row = await KnowledgeRepository(db_session).get_active_by_id(record.id)
        assert row is not None
        assert row.original_text == original_text
        # embed 只对拼接文本调用一次
        embed_mock.assert_awaited_once_with([original_text])
        # qdrant: point id == PG 主键, payload 恰 6 字段且不含问答原文 (设计 D7)
        qc.upsert.assert_awaited_once()
        point = qc.upsert.call_args.kwargs["points"][0]
        assert point.id == record.id
        assert set(point.payload.keys()) == _QDRANT_PAYLOAD_FIELDS
        assert point.payload["knowledge_id"] == record.id
        assert point.payload["knowledge_base_id"] == "kb-001"
        assert point.payload["file_name"] == "手工录入"
        assert point.payload["business_module"] == "billing"
        assert point.payload["status"] == 1
        assert point.payload["uploader"] == "tester"
        assert "question" not in point.payload
        assert "answer" not in point.payload
        assert "original_text" not in point.payload

    async def test_lock_contention_rejected_without_writes(self, db_session: AsyncSession) -> None:
        """抢锁失败 (同内容并发请求持锁): 报「处理中」, 不 embed 不写 PG"""
        lock_client = _make_lock_client(acquire_return=None)
        embed_mock = AsyncMock(return_value=[[0.1]])
        qc = _mock_qdrant()
        req = KnowledgeCreateRequest(question="并发问题", answer="并发回答", knowledge_base_id="kb-001")

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=lock_client),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
            pytest.raises(AppException) as exc_info,
        ):
            await create_knowledge_qa(db_session, req, uploader="tester")

        assert "正在处理中" in exc_info.value.message
        assert exc_info.value.code == 1001
        embed_mock.assert_not_awaited()
        qc.upsert.assert_not_awaited()
        rows = (
            (await db_session.execute(select(Knowledge).where(Knowledge.original_text == "并发问题\n并发回答")))
            .scalars()
            .all()
        )
        assert rows == []

    async def test_duplicate_content_rejected_without_writes(self, db_session: AsyncSession) -> None:
        """查重命中既有条目 (文件导入产物同指纹): 报「内容重复」, 不 embed 不产生新写入"""
        original_text = "Q1\nA1"
        md5 = _qa_md5(original_text)
        await _create_knowledge(db_session, file_record_id=None, file_md5=md5)
        embed_mock = AsyncMock(return_value=[[0.1]])
        qc = _mock_qdrant()
        req = KnowledgeCreateRequest(question="Q1", answer="A1", knowledge_base_id="kb-001")

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
            pytest.raises(AppException) as exc_info,
        ):
            await create_knowledge_qa(db_session, req, uploader="tester")

        assert "内容重复" in exc_info.value.message
        embed_mock.assert_not_awaited()
        qc.upsert.assert_not_awaited()
        rows = (await db_session.execute(select(Knowledge).where(Knowledge.content_md5 == md5))).scalars().all()
        assert len(rows) == 1

    async def test_commit_happens_inside_lock(self, db_session: AsyncSession) -> None:
        """审核 C2: commit 必须发生在锁释放前 (READ COMMITTED 下未提交行对并发查重不可见, 提前释放防双插失效)"""
        events: List[str] = []
        lock_client = _make_lock_client(events=events)
        qc = _mock_qdrant()
        req = KnowledgeCreateRequest(question="临界区", answer="顺序断言", knowledge_base_id="kb-001")

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=lock_client),
            ),
            patch("app.services.knowledge_service.embed_texts", AsyncMock(return_value=[[0.1]])),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            db_session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
            record = await create_knowledge_qa(db_session, req, uploader="tester")

        assert record.id is not None
        assert events == ["acquire", "commit", "release"]


class TestUpdateKnowledgeQaRequestSchema:
    """KnowledgeUpdateRequest: QA 形态长度上限 (与新增同限, 设计 D10)"""

    def test_boundary_lengths_accepted(self) -> None:
        """恰在上限通过 (schema 层仅校验不归一化)"""
        req = KnowledgeUpdateRequest(id=1, question="问" * 500, answer="答" * 5000)
        assert req.question == "问" * 500
        assert req.answer == "答" * 5000

    def test_overlong_rejected(self) -> None:
        """超限抛业务异常, 提示「超长」"""
        with pytest.raises(AppException) as exc_info:
            KnowledgeUpdateRequest(id=1, question="问" * 501, answer="答")
        assert "超长" in exc_info.value.message
        with pytest.raises(AppException) as exc_info:
            KnowledgeUpdateRequest(id=1, question="问", answer="答" * 5001)
        assert "超长" in exc_info.value.message


@pytest.mark.usefixtures("db_session")
class TestUpdateKnowledgeQa:
    """update_knowledge: QA/纯文本双形态互斥 + 查重排除自身 + 仅元数据不进锁 (spec「单条编辑知识」)"""

    async def test_qa_mode_recomputes_and_reembeds(self, db_session: AsyncSession) -> None:
        """QA 形态成功: 重拼/指纹重算/长度重算/question+answer 落库/重新 embed+upsert, 三者一致"""
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5="old-content-md5")
        qc = _mock_qdrant()
        embed_mock = AsyncMock(return_value=[[0.9, 0.8]])
        original_text = "改后的问题\n改后的回答"

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            req = KnowledgeUpdateRequest(id=knowledge.id, question="改后的问题", answer="改后的回答")
            record = await update_knowledge(db_session, req)

        # original_text / content_md5 / content_size 三者一致
        assert record.original_text == original_text
        assert record.content_md5 == _qa_md5(original_text)
        assert record.content_size == len(original_text)
        assert record.question == "改后的问题"
        assert record.answer == "改后的回答"
        # 重新向量化: embed 参数为新拼接文本, qdrant point id 不变
        embed_mock.assert_awaited_once_with([original_text])
        qc.upsert.assert_awaited_once()
        point = qc.upsert.call_args.kwargs["points"][0]
        assert point.id == knowledge.id
        # 落库生效
        row = await KnowledgeRepository(db_session).get_active_by_id(knowledge.id)
        assert row is not None
        assert row.content_md5 == _qa_md5(original_text)
        assert row.original_text == original_text

    async def test_text_mode_behavior_unchanged(self, db_session: AsyncSession) -> None:
        """纯文本形态 (仅传 original_text): 指纹重算 + 重向量化, question/answer 保持原值"""
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5="old-text-md5")
        qc = _mock_qdrant()
        embed_mock = AsyncMock(return_value=[[0.5]])
        new_text = "全新的纯文本内容"

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            req = KnowledgeUpdateRequest(id=knowledge.id, original_text=new_text)
            record = await update_knowledge(db_session, req)

        assert record.original_text == new_text
        assert record.content_md5 == _qa_md5(new_text)
        assert record.content_size == len(new_text)
        # 纯文本形态不改问答字段
        assert record.question == "Q1"
        assert record.answer == "A1"
        embed_mock.assert_awaited_once_with([new_text])
        qc.upsert.assert_awaited_once()

    async def test_qa_and_text_mutually_exclusive(self, db_session: AsyncSession) -> None:
        """original_text 与 question/answer 同传: 报「互斥」, 条目保持原状"""
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5="mutex-md5")

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", AsyncMock()),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
        ):
            req = KnowledgeUpdateRequest(id=knowledge.id, original_text="文本", question="问题", answer="回答")
            with pytest.raises(AppException) as exc_info:
                await update_knowledge(db_session, req)

        assert "互斥" in exc_info.value.message
        row = await KnowledgeRepository(db_session).get_active_by_id(knowledge.id)
        assert row is not None
        assert row.original_text == "Q1\nA1"
        assert row.content_md5 == "mutex-md5"

    async def test_qa_missing_answer_rejected(self, db_session: AsyncSession) -> None:
        """仅传 question 缺 answer: 报「必须同时传入」"""
        with pytest.raises(AppException) as exc_info:
            await update_knowledge(db_session, KnowledgeUpdateRequest(id=1, question="只有问题"))
        assert "同时传入" in exc_info.value.message

    async def test_qa_blank_answer_rejected(self, db_session: AsyncSession) -> None:
        """answer 纯空格: 报「不能为空」"""
        with pytest.raises(AppException) as exc_info:
            await update_knowledge(db_session, KnowledgeUpdateRequest(id=1, question="问题", answer="   "))
        assert "不能为空" in exc_info.value.message

    async def test_md5_conflict_keeps_record_untouched(self, db_session: AsyncSession) -> None:
        """编辑撞他条 md5: 报「内容重复」, 文本/指纹/元数据全部保持原状 (赋值在查重之后)"""
        other_md5 = _qa_md5("Q1\nA1")
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5="own-original-md5")
        await _create_knowledge(db_session, file_record_id=None, file_md5=other_md5)
        before_modified_time = knowledge.last_modified_time

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", AsyncMock()),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
        ):
            req = KnowledgeUpdateRequest(
                id=knowledge.id,
                question="Q1",
                answer="A1",
                status=0,
                hotness=5,
                business_module="should-not-apply",
            )
            with pytest.raises(AppException) as exc_info:
                await update_knowledge(db_session, req)

        assert "内容重复" in exc_info.value.message
        row = await KnowledgeRepository(db_session).get_active_by_id(knowledge.id)
        assert row is not None
        # 文本/指纹/长度零变更
        assert row.original_text == "Q1\nA1"
        assert row.question == "Q1"
        assert row.answer == "A1"
        assert row.content_md5 == "own-original-md5"
        assert row.content_size == 5
        # 同时传入的元数据也零变更
        assert row.status == 1
        assert row.hotness == 0
        assert row.business_module == ""
        assert row.last_modified_time == before_modified_time

    async def test_same_as_own_content_not_duplicate(self, db_session: AsyncSession) -> None:
        """编辑传回与自身相同的 QA 内容: exclude_id 排除自身, 不误报重复"""
        original_text = "Q1\nA1"
        md5 = _qa_md5(original_text)
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5=md5)
        embed_mock = AsyncMock(return_value=[[0.3]])

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
        ):
            req = KnowledgeUpdateRequest(id=knowledge.id, question="Q1", answer="A1")
            record = await update_knowledge(db_session, req)

        assert record.content_md5 == md5
        embed_mock.assert_awaited_once_with([original_text])

    async def test_metadata_only_skips_lock_and_embed(self, db_session: AsyncSession) -> None:
        """仅改 status/business_module/hotness: 不进锁 (无 Redis 依赖) 不 embed, 不因自身指纹误报查重"""
        original_text = "Q1\nA1"
        md5 = _qa_md5(original_text)
        knowledge = await _create_knowledge(db_session, file_record_id=None, file_md5=md5)
        redis_getter = AsyncMock()
        embed_mock = AsyncMock()

        with (
            patch("app.services.knowledge_service.get_redis_client", redis_getter),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
        ):
            req = KnowledgeUpdateRequest(id=knowledge.id, status=0, hotness=5, business_module="billing")
            record = await update_knowledge(db_session, req)

        redis_getter.assert_not_awaited()
        embed_mock.assert_not_awaited()
        assert record.status == 0
        assert record.hotness == 5
        assert record.business_module == "billing"
        # 文本与指纹不变
        assert record.original_text == original_text
        assert record.content_md5 == md5
