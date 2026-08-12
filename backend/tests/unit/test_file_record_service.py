#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_file_record_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 归零清理服务 cleanup_if_zero 单元测试 (覆盖全部分支, 断言真删/未删返回值 + 锁 CM 行为)

import uuid
from datetime import datetime, timezone
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from qcloud_cos import CosServiceError

from app.core.redis import LOCK_DEFAULT_TTL, RedisClient
from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository
from app.services.file_record_service import cleanup_if_zero

_MD5 = uuid.uuid4().hex
_FILE_KEY = "ai-customer-service/knowledge/2026-08-03/faq.txt"
_LOCK_KEY = f"lock:file_md5:{_MD5}"


def _make_lock_client(acquire_return: Optional[str] = "token") -> RedisClient:
    """
    真实 RedisClient (唯一 host 规避单例) + mock 锁原语, 使 lock() 上下文管理器走真实逻辑

    acquire_lock/release_lock 被 mock, 但 @asynccontextmanager 装饰的 lock() 方法真实执行,
    从而在调用方测试里同时验证业务路径与 CM 的自动释放语义
    (token None 跳过释放 / 正常退出与异常退出均释放)。

    :param acquire_return: acquire_lock 返回值 ("token"=抢占成功, None=冲突)
    :type acquire_return: Optional[str]
    :return: 锁原语已 mock 的 RedisClient 实例
    :rtype: RedisClient
    """
    client = RedisClient(host=f"test-{uuid.uuid4().hex}", port=6379, db=0, password="pw")
    client.acquire_lock = AsyncMock(return_value=acquire_return)
    client.release_lock = AsyncMock()
    return client


async def _create_record(db_session, ref_count: int = 0) -> FileRecord:
    """Helper: 创建一条文件资产记录"""
    record = FileRecord(
        uploader="admin",
        file_name="faq.txt",
        file_size_kb=2,
        file_md5=_MD5,
        ref_count=ref_count,
        file_key=_FILE_KEY,
        download_url="https://bucket.cos.region.myqcloud.com/ai-customer-service/knowledge/2026-08-03/faq.txt",
        upload_source=1,
        upload_status=3,
        file_type="txt",
        business_module="knowledge",
    )
    db_session.add(record)
    await db_session.flush()
    return record


@pytest.mark.usefixtures("db_session")
class TestCleanupIfZero:
    """cleanup_if_zero 分支覆盖"""

    async def test_1_ref_count_positive_skips(self, db_session) -> None:
        """分支①: ref_count > 0 直接返回 False, 不抢锁不删 (未进入锁)"""
        record = await _create_record(db_session, ref_count=1)

        with (
            patch("app.services.file_record_service.get_cos_uploader") as mock_get_uploader,
            patch("app.services.file_record_service.get_redis_client", AsyncMock()) as mock_get_redis,
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is False
        # ref>0 快路径: 未获取 redis client, 未进入锁
        mock_get_redis.assert_not_awaited()
        mock_get_uploader.assert_not_called()
        got = await FileRecordRepository(db_session).get_by_id(record.id)
        assert got is not None

    async def test_2_zero_double_check_ok_deletes(self, db_session) -> None:
        """分支②: ref_count<=0 抢锁双检仍<=0 → DB 物理删 + commit → COS 删, 返回 True"""
        record = await _create_record(db_session, ref_count=0)
        uploader = MagicMock()
        uploader.delete_object = AsyncMock()
        client = _make_lock_client()

        with (
            patch(
                "app.services.file_record_service.get_cos_uploader",
                return_value=uploader,
            ),
            patch(
                "app.services.file_record_service.get_redis_client",
                AsyncMock(return_value=client),
            ),
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is True
        client.acquire_lock.assert_awaited_once_with(_LOCK_KEY, LOCK_DEFAULT_TTL)
        uploader.delete_object.assert_awaited_once_with(_FILE_KEY)
        client.release_lock.assert_awaited_once_with(_LOCK_KEY, "token")
        # 物理删生效: 行已从 file_records 表移除 (不能再 refresh, 行已消失)
        assert await FileRecordRepository(db_session).get_by_id(record.id) is None

    async def test_3_double_check_finds_reuse_aborts(self, db_session) -> None:
        """分支③: 双检发现 ref_count 已回升 >0 → 放弃清理, 返回 False (锁仍正常释放)"""
        record = await _create_record(db_session, ref_count=0)
        rising = MagicMock()
        rising.ref_count = 1  # 第二次 SELECT 模拟并发复用回升

        repo_mock = MagicMock()
        repo_mock.get_by_id = AsyncMock(side_effect=[record, rising])
        repo_mock.physical_delete = AsyncMock()
        repo_mock.mark_pending_delete = AsyncMock()
        uploader = MagicMock()
        uploader.delete_object = AsyncMock()
        client = _make_lock_client()

        with (
            patch(
                "app.services.file_record_service.FileRecordRepository",
                return_value=repo_mock,
            ),
            patch(
                "app.services.file_record_service.get_cos_uploader",
                return_value=uploader,
            ),
            patch(
                "app.services.file_record_service.get_redis_client",
                AsyncMock(return_value=client),
            ),
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is False
        client.acquire_lock.assert_awaited_once_with(_LOCK_KEY, LOCK_DEFAULT_TTL)
        client.release_lock.assert_awaited_once_with(_LOCK_KEY, "token")
        uploader.delete_object.assert_not_awaited()
        repo_mock.physical_delete.assert_not_awaited()
        repo_mock.mark_pending_delete.assert_not_awaited()

    async def test_4_cos_delete_error_db_already_deleted(self, db_session) -> None:
        """分支④: COS 删除异常 → DB 行已物理删 (不可逆), 记日志返回 False, 对象残留 (锁仍释放)"""
        record = await _create_record(db_session, ref_count=0)
        uploader = MagicMock()
        uploader.delete_object = AsyncMock(
            side_effect=CosServiceError(
                method="DELETE",
                message="<Error><Code>Internal</Code></Error>",
                status_code=500,
            )
        )
        client = _make_lock_client()

        with (
            patch("app.services.file_record_service.logger") as mock_logger,
            patch(
                "app.services.file_record_service.get_cos_uploader",
                return_value=uploader,
            ),
            patch(
                "app.services.file_record_service.get_redis_client",
                AsyncMock(return_value=client),
            ),
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is False
        # COS 异常被吞, 但锁仍由 CM 正常释放
        client.release_lock.assert_awaited_once_with(_LOCK_KEY, "token")
        # DB 行已在 COS 删之前被 physical_delete + savepoint commit 移除
        assert await FileRecordRepository(db_session).get_by_id(record.id) is None
        mock_logger.error.assert_called_once()

    async def test_5_lock_acquisition_failure_marks_pending(self, db_session) -> None:
        """分支⑤: 抢锁失败 (acquire 返回 None) → mark_pending 返回 False (供 cleanup_task 兜底重试), 不释放未持有的锁"""
        record = await _create_record(db_session, ref_count=0)
        client = _make_lock_client(acquire_return=None)

        with (
            patch("app.services.file_record_service.get_cos_uploader") as mock_get_uploader,
            patch(
                "app.services.file_record_service.get_redis_client",
                AsyncMock(return_value=client),
            ),
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is False
        client.acquire_lock.assert_awaited_once_with(_LOCK_KEY, LOCK_DEFAULT_TTL)
        client.release_lock.assert_not_awaited()  # 抢锁失败, 未持有锁不释放
        mock_get_uploader.assert_not_called()
        # 抢锁失败 mark_pending, 让 cleanup_task 兜底任务 5min 后重试 (避免低频 md5 泄漏)
        await db_session.refresh(record)
        assert record.pending_delete_at is not None
        got = await FileRecordRepository(db_session).get_by_id(record.id)
        assert got is not None

    async def test_6_record_not_found_returns(self, db_session) -> None:
        """分支⑥: 记录不存在 → 返回 False (未进入锁)"""
        with (
            patch("app.services.file_record_service.get_cos_uploader") as mock_get_uploader,
            patch("app.services.file_record_service.get_redis_client", AsyncMock()) as mock_get_redis,
        ):
            result = await cleanup_if_zero(db_session, 999999)

        assert result is False
        mock_get_redis.assert_not_awaited()  # 查不到早返, 未进入锁
        mock_get_uploader.assert_not_called()

    async def test_7_ref_count_positive_clears_stale_pending(self, db_session) -> None:
        """分支⑦: ref_count>0 且残留 pending_delete_at → 清标记, 不抢锁不删, 返回 False"""
        record = await _create_record(db_session, ref_count=1)
        record.pending_delete_at = datetime.now(timezone.utc)
        await db_session.flush()

        with (
            patch("app.services.file_record_service.get_cos_uploader") as mock_get_uploader,
            patch("app.services.file_record_service.get_redis_client", AsyncMock()) as mock_get_redis,
        ):
            result = await cleanup_if_zero(db_session, record.id)

        assert result is False
        mock_get_redis.assert_not_awaited()  # ref>0 快路径, 未进入锁
        mock_get_uploader.assert_not_called()
        # 残留 pending 被清除 (避免 scheduler 反复扫描重试)
        await db_session.refresh(record)
        assert record.pending_delete_at is None
        got = await FileRecordRepository(db_session).get_by_id(record.id)
        assert got is not None
        assert got.ref_count == 1
