#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 API 集成测试 (导入 COS 链路 + 删除 ref_count 联动 + 手工新增 QA 双写/短锁并发)

import hashlib
import json
import uuid
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.core.redis as redis_module
from app.core.redis import RedisClient, get_redis_client
from app.models.file_record import FileRecord
from app.models.knowledge import Knowledge
from app.repositories.file_record_repository import FileRecordRepository
from app.repositories.knowledge import KnowledgeRepository
from utils.cos_uploader import CosUploadResult

_COS_KEY = "ai-customer-service/knowledge/2026-08-03/hello.txt"
_ACCESS_URL = "https://bucket.cos.ap-guangzhou.myqcloud.com/ai-customer-service/knowledge/2026-08-03/hello.txt"


def _make_lock_client(acquire_return: Optional[str] = "token") -> RedisClient:
    """
    真实 RedisClient (唯一 host 规避单例) + mock 锁原语, 使 lock() 上下文管理器走真实逻辑

    :param acquire_return: acquire_lock 返回值 ("token"=抢占成功, None=冲突)
    :type acquire_return: Optional[str]
    :return: 锁原语已 mock 的 RedisClient 实例
    :rtype: RedisClient
    """
    client = RedisClient(host=f"test-{uuid.uuid4().hex}", port=6379, db=0, password="pw")
    client.acquire_lock = AsyncMock(return_value=acquire_return)
    client.release_lock = AsyncMock()
    return client


def _import_knowledge_content() -> bytes:
    """合法 txt 文件内容"""
    return b"Q1\nA1"


async def _create_knowledge(db_session, file_record_id, file_md5: str = "content-md5-1") -> Knowledge:
    import time

    now_ms = int(time.time() * 1000)
    record = Knowledge(
        file_record_id=file_record_id,
        file_name="hello.txt",
        line_number=1,
        uploader="testuser",
        upload_time=now_ms,
        last_modified_time=now_ms,
        upload_source=1,
        file_type="txt",
        knowledge_base_id="kb-001",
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


async def _create_file_record(db_session, md5: str, ref_count: int = 1) -> FileRecord:
    record = FileRecord(
        uploader="testuser",
        file_name="hello.txt",
        file_size_kb=1,
        file_md5=md5,
        ref_count=ref_count,
        file_key=_COS_KEY,
        download_url=_ACCESS_URL,
        upload_source=1,
        upload_status=3,
        file_type="txt",
        business_module="knowledge",
    )
    db_session.add(record)
    await db_session.flush()
    return record


@pytest.mark.usefixtures("db_session")
class TestKnowledgeAPI:
    """知识库 API 集成测试"""

    # ── 导入 ────────────────────────────────────────────

    async def test_import_without_auth(self, db_client: AsyncClient):
        """未认证用户无法导入"""
        resp = await db_client.post(
            "/knowledge/import",
            data={"knowledge_base_id": "kb-001"},
            files={"file": ("test.txt", b"hello world", "text/plain")},
        )
        assert resp.status_code in (401, 403)

    async def test_import_unsupported_type(self, auth_client: AsyncClient):
        """不支持的文件类型返回业务错误 (code≠0)"""
        resp = await auth_client.post(
            "/knowledge/import",
            data={"knowledge_base_id": "kb-001"},
            files={"file": ("test.pdf", b"%PDF-1.4...", "application/pdf")},
        )
        data = resp.json()
        assert data.get("code", 0) != 0, f"期望业务 code 非 0: {data}"
        assert "不支持的文件类型" in data.get("msg", "")

    async def test_import_empty_file_returns_400(self, auth_client: AsyncClient):
        """空文件返回业务错误 (code≠0)"""
        resp = await auth_client.post(
            "/knowledge/import",
            data={"knowledge_base_id": "kb-001"},
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        data = resp.json()
        assert data.get("code", 0) != 0, f"期望业务 code 非 0: {data}"
        assert "文件内容为空" in data.get("msg", "")

    async def test_import_success_registers_file_record(self, auth_client: AsyncClient, db_session):
        """上传新文件: 登记 file_record(ref_count=0, 已上传) + 发布含 cos_key/file_record_id 的任务"""
        content = _import_knowledge_content()
        md5 = hashlib.md5(content).hexdigest()
        redis_conn = MagicMock()
        redis_conn.xadd = AsyncMock(return_value="msg-id")
        redis_conn.aclose = AsyncMock()
        redis_cls = MagicMock()
        redis_cls.from_url.return_value = redis_conn
        uploader = MagicMock()
        uploader.upload_bytes = AsyncMock(return_value=CosUploadResult(file_name="hello.txt", access_url=_ACCESS_URL))

        with (
            patch(
                "app.api.endpoints.knowledge.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.api.endpoints.knowledge.get_cos_uploader", return_value=uploader),
            patch("app.services.knowledge_service.AIORedis", redis_cls),
        ):
            resp = await auth_client.post(
                "/knowledge/import",
                data={"knowledge_base_id": "kb-001"},
                files={"file": ("hello.txt", content, "text/plain")},
            )

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "task_id" in data
        assert "message" in data

        # file_record 已登记 (ref_count=0, 已上传, 来源=知识库导入)
        record = await FileRecordRepository(db_session).find_by_md5(md5)
        assert record is not None
        assert record.ref_count == 0
        assert record.upload_status == 3
        assert record.upload_source == 1
        assert record.file_type == "txt"
        assert record.file_key == _COS_KEY

        # 任务载荷: cos_key + file_record_id, 无 file_path 残留
        redis_conn.xadd.assert_awaited_once()
        stream = redis_conn.xadd.call_args.args[0]
        fields = redis_conn.xadd.call_args.args[1]
        assert stream == "knowledge_import_stream"
        payload = json.loads(fields["data"])
        assert payload["cos_key"] == _COS_KEY
        assert payload["file_record_id"] == record.id
        assert "file_path" not in payload

    async def test_import_same_md5_reuses_without_upload(self, auth_client: AsyncClient, db_session):
        """同 md5 复用: 不重复上传 COS, 任务指向既有 file_record_id"""
        content = _import_knowledge_content()
        md5 = hashlib.md5(content).hexdigest()
        existing = await _create_file_record(db_session, md5=md5, ref_count=0)
        redis_conn = MagicMock()
        redis_conn.xadd = AsyncMock(return_value="msg-id")
        redis_conn.aclose = AsyncMock()
        redis_cls = MagicMock()
        redis_cls.from_url.return_value = redis_conn
        uploader = MagicMock()
        uploader.upload_bytes = AsyncMock()

        with (
            patch(
                "app.api.endpoints.knowledge.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.api.endpoints.knowledge.get_cos_uploader", return_value=uploader),
            patch("app.services.knowledge_service.AIORedis", redis_cls),
        ):
            resp = await auth_client.post(
                "/knowledge/import",
                data={"knowledge_base_id": "kb-001"},
                files={"file": ("hello.txt", content, "text/plain")},
            )

        assert resp.status_code == 200
        # 未重复上传
        uploader.upload_bytes.assert_not_awaited()
        # 任务指向既有 file_record, cos_key 复用
        fields = redis_conn.xadd.call_args.args[1]
        payload = json.loads(fields["data"])
        assert payload["file_record_id"] == existing.id
        assert payload["cos_key"] == _COS_KEY
        # 该 md5 仅一条活跃记录
        rows = (await db_session.execute(select(FileRecord).where(FileRecord.file_md5 == md5))).scalars().all()
        assert len(rows) == 1

    async def test_import_lock_busy_returns_error(self, auth_client: AsyncClient):
        """抢 md5 锁失败 (并发同 md5 上传中): 拒绝请求让客户端重试, 不进入临界区不上传 COS"""
        content = _import_knowledge_content()
        uploader = MagicMock()
        uploader.upload_bytes = AsyncMock()

        with (
            patch(
                "app.api.endpoints.knowledge.get_redis_client",
                AsyncMock(return_value=_make_lock_client(acquire_return=None)),
            ),
            patch("app.api.endpoints.knowledge.get_cos_uploader", return_value=uploader),
        ):
            resp = await auth_client.post(
                "/knowledge/import",
                data={"knowledge_base_id": "kb-001"},
                files={"file": ("hello.txt", content, "text/plain")},
            )

        data = resp.json()
        assert data.get("code", 0) != 0, f"期望业务 code 非 0: {data}"
        assert "请稍后重试" in data.get("msg", "")
        # 抢锁失败 → 不进入去重临界区, 不上传 COS
        uploader.upload_bytes.assert_not_awaited()

    # ── 列表 ────────────────────────────────────────────

    async def test_list_empty(self, auth_client: AsyncClient):
        """过滤条件无命中时列表返回空 (测试库含既有数据, 用不存在的业务模块隔离)"""
        resp = await auth_client.post(
            "/knowledge/list",
            json={"page_size": 10, "business_module": "__no_such_module__"},
        )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["items"] == []
        assert data["next_cursor"] is None

    # ── Schema 验证 ─────────────────────────────────────

    async def test_list_request_validation(self, auth_client: AsyncClient):
        """分页参数校验: page_size 不能超过 100"""
        resp = await auth_client.post(
            "/knowledge/list",
            json={"page_size": 200},
        )
        assert resp.status_code == 422

    async def test_set_status_validation(self, auth_client: AsyncClient):
        """状态切换请求校验: status 缺失时返回 422"""
        resp = await auth_client.post(
            "/knowledge/set-status",
            json={"id": 1},
        )
        assert resp.status_code == 422

    async def test_delete_validation(self, auth_client: AsyncClient):
        """删除请求校验: id 缺失时返回 422"""
        resp = await auth_client.post(
            "/knowledge/delete",
            json={},
        )
        assert resp.status_code == 422

    # ── 删除联动 ref_count ──────────────────────────────

    async def test_delete_decrements_ref_count(self, auth_client: AsyncClient, db_session):
        """删除一条知识: 物理删 + ref_count 递减 (>0 不触发清理)"""
        md5 = hashlib.md5(_import_knowledge_content()).hexdigest()
        fr = await _create_file_record(db_session, md5=md5, ref_count=2)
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
            resp = await auth_client.post("/knowledge/delete", json={"id": knowledge.id})

        assert resp.status_code == 200
        assert await KnowledgeRepository(db_session).get_active_by_id(knowledge.id) is None
        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 1
        mock_cleanup.assert_not_awaited()

    async def test_delete_last_reference_triggers_cleanup(self, auth_client: AsyncClient, db_session):
        """删除最后一条引用: ref_count 归零, 事务外触发归零清理"""
        md5 = hashlib.md5(_import_knowledge_content()).hexdigest()
        fr = await _create_file_record(db_session, md5=md5, ref_count=1)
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
            resp = await auth_client.post("/knowledge/delete", json={"id": knowledge.id})

        assert resp.status_code == 200
        got = await FileRecordRepository(db_session).get_by_id(fr.id)
        assert got is not None
        assert got.ref_count == 0
        mock_cleanup.assert_awaited_once_with(db_session, fr.id)

    async def test_delete_null_file_record_skips_linkage(self, auth_client: AsyncClient, db_session):
        """历史数据 file_record_id 为 NULL: 跳过 ref_count 联动"""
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
            resp = await auth_client.post("/knowledge/delete", json={"id": knowledge.id})

        assert resp.status_code == 200
        assert await KnowledgeRepository(db_session).get_active_by_id(knowledge.id) is None
        mock_cleanup.assert_not_awaited()

    async def test_delete_cleanup_failure_returns_success(self, auth_client: AsyncClient, db_session):
        """归零清理抛非 COS 异常: 删除已提交, 接口仍返回成功 (不冒 500, 留 scheduler 兜底)"""
        md5 = hashlib.md5(_import_knowledge_content()).hexdigest()
        fr = await _create_file_record(db_session, md5=md5, ref_count=1)
        knowledge = await _create_knowledge(db_session, file_record_id=fr.id)
        qc = MagicMock()
        qc.delete = AsyncMock()

        with (
            patch(
                "app.services.knowledge_service.cleanup_if_zero",
                AsyncMock(side_effect=RuntimeError("db deadlock")),
            ) as mock_cleanup,
            patch(
                "app.services.knowledge_service.get_qdrant_client",
                AsyncMock(return_value=qc),
            ),
        ):
            resp = await auth_client.post("/knowledge/delete", json={"id": knowledge.id})

        # 删除已提交: 不因归零清理失败而冒 500
        assert resp.status_code == 200
        assert await KnowledgeRepository(db_session).get_active_by_id(knowledge.id) is None
        # 归零清理被调用一次 (异常被吞, 留 scheduler 兜底)
        mock_cleanup.assert_awaited_once()


# ── 手工新增 QA (POST /knowledge/create) ──────────────


def _mock_qdrant() -> MagicMock:
    """upsert 已 mock 的 Qdrant 客户端"""
    qc = MagicMock()
    qc.upsert = AsyncMock()
    return qc


@pytest.mark.usefixtures("db_session")
class TestKnowledgeCreateAPI:
    """POST /knowledge/create: 手工新增 QA 同步双写 (spec「手工新增 QA 条目」)"""

    async def test_create_success_dual_write(self, auth_client: AsyncClient, db_session):
        """成功: 业务 code=0 + 溯源占位值 + PG 行落库 + qdrant payload 不含问答原文"""
        qc = _mock_qdrant()
        embed_mock = AsyncMock(return_value=[[0.1, 0.2]])
        original_text = "如何开发票\n进入订单详情点击开票"

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            resp = await auth_client.post(
                "/knowledge/create",
                json={
                    "question": "如何开发票",
                    "answer": "进入订单详情点击开票",
                    "knowledge_base_id": "kb-001",
                },
            )

        # 域内约定: 业务 code 表达成败, 不锁 HTTP 状态码
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        item = body["data"]
        assert item["id"] > 0
        assert item["original_text"] == original_text
        assert item["file_name"] == "手工录入"
        assert item["file_type"] == "qa"
        assert item["upload_source"] == 2
        assert item["status"] == 1
        # PG 行: 溯源占位值 + 初始值 (设计 D5)
        row = (await db_session.execute(select(Knowledge).where(Knowledge.id == item["id"]))).scalars().one()
        assert row.file_record_id is None
        assert row.line_number == 0
        assert row.recall_count == 0
        assert row.hotness == 0
        assert row.uploader == "testuser"
        assert row.content_md5 == hashlib.md5(original_text.encode("utf-8")).hexdigest()
        assert row.content_size == len(original_text)
        # qdrant: point id == PG 主键, payload 恰 6 字段且不含问答原文
        qc.upsert.assert_awaited_once()
        point = qc.upsert.call_args.kwargs["points"][0]
        assert point.id == row.id
        assert point.payload["knowledge_id"] == row.id
        assert point.payload["file_name"] == "手工录入"
        assert "question" not in point.payload
        assert "answer" not in point.payload
        assert "original_text" not in point.payload
        embed_mock.assert_awaited_once_with([original_text])

    async def test_create_duplicate_content_rejected(self, auth_client: AsyncClient, db_session):
        """与既有条目 (文件导入产物) 同指纹: 业务错误「内容重复」, 无新写入不 embed"""
        md5 = hashlib.md5(b"Q1\nA1").hexdigest()
        await _create_knowledge(db_session, file_record_id=None, file_md5=md5)
        embed_mock = AsyncMock(return_value=[[0.1]])
        qc = _mock_qdrant()

        with (
            patch(
                "app.services.knowledge_service.get_redis_client",
                AsyncMock(return_value=_make_lock_client()),
            ),
            patch("app.services.knowledge_service.embed_texts", embed_mock),
            patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
        ):
            resp = await auth_client.post(
                "/knowledge/create",
                json={"question": "Q1", "answer": "A1", "knowledge_base_id": "kb-001"},
            )

        body = resp.json()
        assert body.get("code", 0) != 0, f"期望业务 code 非 0: {body}"
        assert "内容重复" in body.get("msg", "")
        embed_mock.assert_not_awaited()
        qc.upsert.assert_not_awaited()
        rows = (await db_session.execute(select(Knowledge).where(Knowledge.content_md5 == md5))).scalars().all()
        assert len(rows) == 1

    async def test_create_without_auth(self, db_client: AsyncClient):
        """未认证用户无法新增"""
        resp = await db_client.post(
            "/knowledge/create",
            json={"question": "问", "answer": "答", "knowledge_base_id": "kb-001"},
        )
        assert resp.status_code in (401, 403)

    async def test_create_overlong_rejected(self, auth_client: AsyncClient):
        """question 超过 500 字符: 业务错误含「超长」"""
        resp = await auth_client.post(
            "/knowledge/create",
            json={"question": "问" * 501, "answer": "答", "knowledge_base_id": "kb-001"},
        )
        body = resp.json()
        assert body.get("code", 0) != 0, f"期望业务 code 非 0: {body}"
        assert "超长" in body.get("msg", "")

    async def test_create_blank_rejected(self, auth_client: AsyncClient):
        """question 纯空格: 业务错误含「不能为空」"""
        resp = await auth_client.post(
            "/knowledge/create",
            json={"question": "   ", "answer": "答", "knowledge_base_id": "kb-001"},
        )
        body = resp.json()
        assert body.get("code", 0) != 0, f"期望业务 code 非 0: {body}"
        assert "不能为空" in body.get("msg", "")


class TestKnowledgeCreateConcurrency:
    """POST /knowledge/create 短锁真实 Redis 行为 (lock:qa_md5:*, Redis 不可达自动 skip)"""

    @pytest.fixture(autouse=True)
    def _cleanup_redis_instances(self):
        """用例前后清理 RedisClient 单例注册表 (连接池绑定事件循环, 轮换后复用旧池会报错)"""
        RedisClient._instances.clear()
        redis_module._instances.clear()
        yield
        RedisClient._instances.clear()
        redis_module._instances.clear()

    async def _probe_redis(self) -> bool:
        """探测真实 Redis 是否可达, 不可达时跳过"""
        try:
            client = await get_redis_client(0)
            conn = await client.get_conn()
            await conn.ping()
            return True
        except Exception:
            return False

    async def test_create_blocked_by_externally_held_lock(self, auth_client: AsyncClient, db_session):
        """锁被他方真实持有: 业务错误「处理中」, 不 embed 不写 PG"""
        if not await self._probe_redis():
            pytest.skip("Redis 不可用, 跳过真实锁测试")
        client = await get_redis_client(0)
        conn = await client.get_conn()
        question = f"并发锁问题-{uuid.uuid4().hex}"
        original_text = f"{question}\n并发锁回答"
        md5 = hashlib.md5(original_text.encode("utf-8")).hexdigest()
        lock_key = f"lock:qa_md5:{md5}"
        # 真实抢占锁 (模拟另一并发请求持锁)
        assert await conn.set(lock_key, "held-by-test", nx=True, ex=60) is True
        try:
            embed_mock = AsyncMock(return_value=[[0.1]])
            qc = _mock_qdrant()
            with (
                patch("app.services.knowledge_service.embed_texts", embed_mock),
                patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=qc)),
            ):
                resp = await auth_client.post(
                    "/knowledge/create",
                    json={"question": question, "answer": "并发锁回答", "knowledge_base_id": "kb-001"},
                )
            body = resp.json()
            assert body.get("code", 0) != 0, f"期望业务 code 非 0: {body}"
            assert "处理中" in body.get("msg", "")
            embed_mock.assert_not_awaited()
            rows = (await db_session.execute(select(Knowledge).where(Knowledge.content_md5 == md5))).scalars().all()
            assert rows == []
        finally:
            await conn.delete(lock_key)

    async def test_serial_same_content_second_rejected(self, auth_client: AsyncClient, db_session):
        """串行双插: 第一次成功, 第二次同内容得「内容重复」, 库中恰一条"""
        if not await self._probe_redis():
            pytest.skip("Redis 不可用, 跳过真实锁测试")
        client = await get_redis_client(0)
        conn = await client.get_conn()
        question = f"串行双插-{uuid.uuid4().hex}"
        original_text = f"{question}\n标准答案"
        md5 = hashlib.md5(original_text.encode("utf-8")).hexdigest()
        lock_key = f"lock:qa_md5:{md5}"
        body = {"question": question, "answer": "标准答案", "knowledge_base_id": "kb-001"}
        try:
            with (
                patch("app.services.knowledge_service.embed_texts", AsyncMock(return_value=[[0.1]])),
                patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
            ):
                first = await auth_client.post("/knowledge/create", json=body)
                second = await auth_client.post("/knowledge/create", json=body)

            assert first.json()["code"] == 0
            second_body = second.json()
            assert second_body.get("code", 0) != 0, f"期望业务 code 非 0: {second_body}"
            assert "内容重复" in second_body.get("msg", "")
            rows = (await db_session.execute(select(Knowledge).where(Knowledge.content_md5 == md5))).scalars().all()
            assert len(rows) == 1
        finally:
            await conn.delete(lock_key)

    async def test_lock_released_after_success(self, auth_client: AsyncClient, db_session):
        """成功后锁已释放 (lock key 不存在), 不阻塞后续同内容请求"""
        if not await self._probe_redis():
            pytest.skip("Redis 不可用, 跳过真实锁测试")
        client = await get_redis_client(0)
        conn = await client.get_conn()
        question = f"锁释放-{uuid.uuid4().hex}"
        original_text = f"{question}\n锁释放回答"
        md5 = hashlib.md5(original_text.encode("utf-8")).hexdigest()
        lock_key = f"lock:qa_md5:{md5}"
        try:
            with (
                patch("app.services.knowledge_service.embed_texts", AsyncMock(return_value=[[0.1]])),
                patch("app.services.knowledge_service.get_qdrant_client", AsyncMock(return_value=_mock_qdrant())),
            ):
                resp = await auth_client.post(
                    "/knowledge/create",
                    json={"question": question, "answer": "锁释放回答", "knowledge_base_id": "kb-001"},
                )

            assert resp.json()["code"] == 0
            assert await client.exists(lock_key) is False
        finally:
            await conn.delete(lock_key)
