#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_cleanup.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 群聊记录 30 天过期清理任务 cleanup_expired_chat_records 集成测试
#        覆盖 4 场景: 过期含图行清理+归零删 COS / 跨行共享图保留 / 无图行直接删 / 物理删而非逻辑删
#        db_session fixture 事务级回滚 + mock COS (get_cos_uploader / MD5 锁)

import uuid
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import RedisClient
from app.models.chat_record import ChatRecordDay
from app.models.file_record import FileRecord
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.file_record_repository import FileRecordRepository
from scheduler.chat_sync.cleanup_expired_task import cleanup_expired_chat_records


class _SessionProxy:
    """
    将清理任务内的 AsyncSessionLocal() 重定向到测试 db_session

    屏蔽 close() 以避免任务 finally 关闭 db_session 破坏测试事务;
    其余属性/方法全部委托给底层 db_session (commit/rollback/execute 等)。
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def close(self) -> None:
        return None

    def __getattr__(self, name: str):
        return getattr(self._session, name)


def _md5() -> str:
    """生成唯一的文件 MD5 (避免测试间冲突)"""
    return uuid.uuid4().hex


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


def _image_message(file_record_id: int) -> Dict[str, Any]:
    """构造一条引用了 file_record 的 image 消息体"""
    return {
        "msgid": "m1",
        "msgtype": "image",
        "from_user": "u1",
        "msgtime": 1699000000000,
        "file_record_id": file_record_id,
    }


def _text_message() -> Dict[str, Any]:
    """构造一条纯文本消息体 (不引用任何 file_record)"""
    return {
        "msgid": "t1",
        "msgtype": "text",
        "from_user": "u1",
        "msgtime": 1699000000000,
        "content": "hello",
    }


async def _create_file_record(
    db_session: AsyncSession,
    md5: str,
    ref_count: int = 1,
    file_key: str = "chat-image/k1.jpg",
) -> FileRecord:
    """预置一条 chat-image 来源的 file_record"""
    return await FileRecordRepository(db_session).insert(
        uploader="x",
        file_name="a.jpg",
        file_size_kb=5,
        file_md5=md5,
        ref_count=ref_count,
        file_key=file_key,
        download_url=f"https://bucket.cos.region.myqcloud.com/{file_key}",
        upload_source=2,
        upload_status=3,
        file_type="jpg",
        business_module="chat-image",
    )


async def _create_chat_record(
    db_session: AsyncSession,
    collect_date: date,
    roomid: str,
    messages: List[Dict[str, Any]],
) -> ChatRecordDay:
    """预置一条 chat_record_days 行"""
    record, _ = await ChatRecordRepository(db_session).upsert(
        collect_date=collect_date,
        roomid=roomid,
        room_name=None,
        messages=messages,
    )
    return record


async def _run_cleanup(db_session: AsyncSession) -> MagicMock:
    """
    以测试 db_session 为事务上下文运行清理任务, 返回 mock 的 COS uploader

    :param db_session: 测试 DB session
    :type db_session: AsyncSession
    :return: 注入的 COS uploader mock (delete_object=AsyncMock)
    :rtype: MagicMock
    """
    uploader = MagicMock()
    uploader.delete_object = AsyncMock()
    with (
        patch(
            "scheduler.chat_sync.cleanup_expired_task.AsyncSessionLocal",
            return_value=_SessionProxy(db_session),
        ),
        patch("app.services.file_record_service.get_cos_uploader", return_value=uploader),
        patch(
            "app.services.file_record_service.get_redis_client",
            AsyncMock(return_value=_make_lock_client()),
        ),
    ):
        await cleanup_expired_chat_records(retention_days=30)
    return uploader


class TestCleanupExpiredChatRecords:
    """cleanup_expired_chat_records 集成行为"""

    async def test_1_expired_image_row_zero_cos_deletes(self, db_session: AsyncSession) -> None:
        """过期含图行清理 + 归零删 COS: 行删 + file_record 物理删 + delete_object 调用 1 次"""
        md5 = _md5()
        fr = await _create_file_record(db_session, md5, ref_count=1, file_key="chat-image/k1.jpg")
        expired = date.today() - timedelta(days=31)
        await _create_chat_record(db_session, expired, "r-exp", [_image_message(fr.id)])

        uploader = await _run_cleanup(db_session)

        chat_repo = ChatRecordRepository(db_session)
        assert await chat_repo.get_by_date_and_room(expired.isoformat(), "r-exp") is None
        uploader.delete_object.assert_awaited_once_with("chat-image/k1.jpg")
        assert await FileRecordRepository(db_session).find_by_md5(md5) is None

    async def test_2_shared_image_keeps_ref_when_row_kept(self, db_session: AsyncSession) -> None:
        """跨行共享图删一行后保留: 未过期行仍引用 → ref_count=1, 不归零不删 COS"""
        md5 = _md5()
        fr = await _create_file_record(db_session, md5, ref_count=2, file_key="chat-image/shared.jpg")
        expired = date.today() - timedelta(days=31)
        fresh = date.today()
        await _create_chat_record(db_session, expired, "r-exp", [_image_message(fr.id)])
        await _create_chat_record(db_session, fresh, "r-fresh", [_image_message(fr.id)])

        uploader = await _run_cleanup(db_session)

        chat_repo = ChatRecordRepository(db_session)
        assert await chat_repo.get_by_date_and_room(expired.isoformat(), "r-exp") is None
        assert await chat_repo.get_by_date_and_room(fresh.isoformat(), "r-fresh") is not None

        remaining = await FileRecordRepository(db_session).find_by_md5(md5)
        assert remaining is not None
        assert remaining.ref_count == 1
        uploader.delete_object.assert_not_awaited()

    async def test_3_text_only_row_deleted_no_cos(self, db_session: AsyncSession) -> None:
        """无图行直接删: 纯文本过期行物理删, 不调 delete_object"""
        expired = date.today() - timedelta(days=40)
        await _create_chat_record(db_session, expired, "r-text", [_text_message()])

        uploader = await _run_cleanup(db_session)

        chat_repo = ChatRecordRepository(db_session)
        assert await chat_repo.get_by_date_and_room(expired.isoformat(), "r-text") is None
        uploader.delete_object.assert_not_awaited()

    async def test_4_physical_delete_not_logical(self, db_session: AsyncSession) -> None:
        """物理删而非逻辑删: 原生查询 (不过滤 is_deleted) 查不到该行"""
        md5 = _md5()
        fr = await _create_file_record(db_session, md5, ref_count=1, file_key="chat-image/phys.jpg")
        expired = date.today() - timedelta(days=31)
        chat = await _create_chat_record(db_session, expired, "r-phys", [_image_message(fr.id)])
        row_id = chat.id

        await _run_cleanup(db_session)

        result = await db_session.execute(select(ChatRecordDay).where(ChatRecordDay.id == row_id))
        assert result.scalar_one_or_none() is None

    async def test_5_shared_fid_two_expired_rows_zero_and_delete_once(self, db_session: AsyncSession) -> None:
        """#4 两行过期共享同一 fid (ref_count=2): 两行都物理删 + ref 2→0 + delete_object 仅 1 次

        根因: cleanup_expired_task.py:86 ``for fid in set(zeroed_file_record_ids)`` 对归零 fid 去重,
        即使同一 fid 被多行归零, cleanup_if_zero 也只调一次 → COS delete_object 仅 1 次。
        """
        md5 = _md5()
        fr = await _create_file_record(db_session, md5, ref_count=2, file_key="chat-image/shared-expired.jpg")
        expired = date.today() - timedelta(days=31)
        # 两行都过期, 都引用同一 fr.id 的图片
        await _create_chat_record(db_session, expired, "r-exp-a", [_image_message(fr.id)])
        await _create_chat_record(db_session, expired, "r-exp-b", [_image_message(fr.id)])

        uploader = await _run_cleanup(db_session)

        chat_repo = ChatRecordRepository(db_session)
        # 两行过期行都物理删
        assert await chat_repo.get_by_date_and_room(expired.isoformat(), "r-exp-a") is None
        assert await chat_repo.get_by_date_and_room(expired.isoformat(), "r-exp-b") is None
        # file_record ref_count 2→0 后归零物理删
        assert await FileRecordRepository(db_session).find_by_md5(md5) is None
        # set 去重 → cleanup_if_zero 单次 → 真删, delete_object 仅 1 次
        uploader.delete_object.assert_awaited_once_with("chat-image/shared-expired.jpg")
