#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_file_record_repository.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产 Repository 单元测试 (db_session 真实建表, 事务回滚)

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository


@pytest.mark.usefixtures("db_session")
class TestFileRecordRepository:
    """文件资产 Repository 单元测试"""

    async def _create(self, db_session, **kwargs) -> FileRecord:
        """Helper: 创建一条文件资产记录"""
        defaults = {
            "uploader": "admin",
            "file_name": "faq.txt",
            "file_size_kb": 2,
            "file_md5": uuid.uuid4().hex,
            "file_key": f"ai-customer-service/knowledge/2026-08-03/faq-{uuid.uuid4().hex[:6]}.txt",
            "download_url": "https://bucket.cos.region.myqcloud.com/ai-customer-service/knowledge/2026-08-03/faq.txt",
            "upload_source": 1,
            "upload_status": 3,
            "file_type": "txt",
            "business_module": "knowledge",
        }
        defaults.update(kwargs)
        record = FileRecord(**defaults)
        db_session.add(record)
        await db_session.flush()
        return record

    async def test_find_by_md5_hit(self, db_session) -> None:
        """活跃命中: 按 md5 查到记录"""
        record = await self._create(db_session)
        repo = FileRecordRepository(db_session)

        got = await repo.find_by_md5(record.file_md5)

        assert got is not None
        assert got.id == record.id

    async def test_find_by_md5_soft_deleted_filtered(self, db_session) -> None:
        """逻辑删除被过滤: 同 md5 已删记录查不到"""
        record = await self._create(db_session)
        record.is_deleted = 1
        await db_session.flush()
        repo = FileRecordRepository(db_session)

        got = await repo.find_by_md5(record.file_md5)

        assert got is None

    async def test_find_existing_by_md5s_returns_hits(self, db_session) -> None:
        """批量命中: 两条记录的 md5 都查到"""
        r1 = await self._create(db_session)
        r2 = await self._create(db_session)
        repo = FileRecordRepository(db_session)

        got = await repo.find_existing_by_md5s([r1.file_md5, r2.file_md5])

        assert {r.file_md5 for r in got} == {r1.file_md5, r2.file_md5}

    async def test_find_existing_by_md5s_partial_and_empty(self, db_session) -> None:
        """部分命中: 仅存在的 md5 返回; 空列表入参返回空列表"""
        r1 = await self._create(db_session)
        repo = FileRecordRepository(db_session)

        got = await repo.find_existing_by_md5s([r1.file_md5, "not-exist-md5"])
        assert {r.file_md5 for r in got} == {r1.file_md5}

        assert await repo.find_existing_by_md5s([]) == []

    async def test_find_existing_by_md5s_filters_soft_deleted(self, db_session) -> None:
        """逻辑删除被过滤: 已删记录的 md5 不在结果中"""
        r1 = await self._create(db_session)
        r1.is_deleted = 1
        await db_session.flush()
        repo = FileRecordRepository(db_session)

        got = await repo.find_existing_by_md5s([r1.file_md5])

        assert got == []

    async def test_get_by_id_not_found(self, db_session) -> None:
        """查询不存在的主键返回 None"""
        repo = FileRecordRepository(db_session)

        got = await repo.get_by_id(999999)

        assert got is None

    async def test_insert(self, db_session) -> None:
        """新建一行记录并返回带 id 的实例"""
        repo = FileRecordRepository(db_session)

        record = await repo.insert(
            uploader="admin",
            file_name="new.txt",
            file_size_kb=1,
            file_md5="insert-md5-1",
            file_key="ai-customer-service/knowledge/2026-08-03/new.txt",
            download_url="https://bucket.cos.region.myqcloud.com/ai-customer-service/knowledge/2026-08-03/new.txt",
            upload_source=1,
            upload_status=3,
            file_type="txt",
            business_module="knowledge",
        )

        assert record.id is not None
        assert record.ref_count == 0
        assert record.is_deleted == 0

    async def test_increment_ref(self, db_session) -> None:
        """ref_count 原子增加"""
        record = await self._create(db_session, ref_count=0)
        repo = FileRecordRepository(db_session)

        await repo.increment_ref(record.id, 5)
        await db_session.refresh(record)

        assert record.ref_count == 5

    async def test_decrement_ref_returning_returns_new_value(self, db_session) -> None:
        """decrement 返回减 1 后的新值"""
        record = await self._create(db_session, ref_count=3)
        repo = FileRecordRepository(db_session)

        new_ref = await repo.decrement_ref_returning(record.id)

        assert new_ref == 2

    async def test_decrement_ref_check_constraint_blocks_negative(self, db_session) -> None:
        """ref_count=0 再 decrement 触发 CHECK 约束报错"""
        record = await self._create(db_session, ref_count=0)
        repo = FileRecordRepository(db_session)

        with pytest.raises(IntegrityError):
            await repo.decrement_ref_returning(record.id)

        # 回滚到事务安全点, 避免污染后续语句
        await db_session.rollback()

    async def test_mark_pending_delete(self, db_session) -> None:
        """标记待清理: pending_delete_at 被置为当前时间"""
        record = await self._create(db_session, pending_delete_at=None)
        repo = FileRecordRepository(db_session)

        await repo.mark_pending_delete(record.id)
        await db_session.refresh(record)

        assert record.pending_delete_at is not None

    async def test_clear_pending_delete(self, db_session) -> None:
        """清除待清理标记: pending_delete_at 置 NULL"""
        now = datetime.now(timezone.utc)
        record = await self._create(db_session, pending_delete_at=now)
        repo = FileRecordRepository(db_session)

        await repo.clear_pending_delete(record.id)
        await db_session.refresh(record)

        assert record.pending_delete_at is None

    async def test_list_pending_cleanup_threshold(self, db_session) -> None:
        """阈值前后过滤: 早于阈值且活跃的记录被列出, 晚于阈值/未标记/已删的排除"""
        now = datetime.now(timezone.utc)
        threshold = now - timedelta(hours=1)

        old_active = await self._create(db_session, pending_delete_at=now - timedelta(hours=2))
        new_active = await self._create(db_session, pending_delete_at=now - timedelta(minutes=10))
        no_flag = await self._create(db_session, pending_delete_at=None)
        old_deleted = await self._create(db_session, pending_delete_at=now - timedelta(hours=3), is_deleted=1)
        repo = FileRecordRepository(db_session)

        pending = await repo.list_pending_cleanup(threshold)
        pending_ids = {r.id for r in pending}

        assert old_active.id in pending_ids
        assert new_active.id not in pending_ids
        assert no_flag.id not in pending_ids
        assert old_deleted.id not in pending_ids
