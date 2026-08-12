#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_image_persist.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: ChatPersister.persist_by_date 带 image_metas 的集成测试
#        验证 首次登记+回填 / 同 md5 复用 +1 / image_metas=None 不影响纯文本

from datetime import date
from typing import Any, Dict, List

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.chat_record import ChatRecordRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_image_service import ChatImageMeta
from scheduler.chat_sync.persister import ChatPersister


def _image_message(
    msgid: str,
    roomid: str = "r1",
    md5sum: str = "abc",
    from_user: str = "u1",
) -> Dict[str, Any]:
    """构造一条 image 消息体（含 register 所需 sdkfileid/md5sum）"""
    msg: Dict[str, Any] = {
        "msgid": msgid,
        "msgtype": "image",
        "roomid": roomid,
        "from_user": from_user,
        "msgtime": 1699000000000,
        "md5sum": md5sum,
        "sdkfileid": "sdkfileid-x",
        "sender_type": 1,
    }
    return msg


def _make_session_factory(
    db_session: AsyncSession,
) -> "async_sessionmaker[AsyncSession]":
    """
    构造绑定到 db_session 同一 connection 的 session 工厂

    共享事务 + savepoint: persist_by_date 内部 ``async with factory() as s`` 开出的短 session
    与 db_session 共用底层 connection, 其 commit 仅释放 savepoint, 由 db_session fixture
    统一回滚, 保证测试隔离。

    :param db_session: 事务级回滚的测试 session
    :type db_session: AsyncSession
    :return: 绑定同一 connection 的异步 session 工厂
    :rtype: async_sessionmaker[AsyncSession]
    """
    return async_sessionmaker(
        bind=db_session.bind,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )


class TestPersistByDateWithImageMetas:
    """persist_by_date 携带 image_metas 的端到端行为"""

    async def test_first_register_backfills_messages_json(self, db_session: AsyncSession) -> None:
        """首次登记: 回填 messages_json 且新建 file_record (ref_count=1, chat-image, upload_source=2)"""
        messages_by_date: Dict[date, List[Dict[str, Any]]] = {date(2026, 8, 3): [_image_message("m1", md5sum="abc")]}
        image_metas: Dict[str, ChatImageMeta] = {
            "m1": ChatImageMeta(
                md5sum="abc",
                filesize_kb=10,
                file_name="m1.jpg",
                access_url="https://bucket.cos.region.myqcloud.com/k1",
                file_key="k1",
            )
        }

        persister = ChatPersister(_make_session_factory(db_session))
        await persister.persist_by_date(
            messages_by_date=messages_by_date,
            last_seq=100,
            image_metas=image_metas,
        )

        chat_repo = ChatRecordRepository(db_session)
        record = await chat_repo.get_by_date_and_room("2026-08-03", "r1")
        assert record is not None
        msg = record.messages_json[0]
        assert msg["file_record_id"] is not None
        assert msg["image_url"] == "https://bucket.cos.region.myqcloud.com/k1"

        file_repo = FileRecordRepository(db_session)
        file_record = await file_repo.find_by_md5("abc")
        assert file_record is not None
        assert file_record.ref_count == 1
        assert file_record.business_module == "chat-image"
        assert file_record.upload_source == 2
        assert file_record.upload_status == 3

    async def test_same_md5_reuse_increments_ref(self, db_session: AsyncSession) -> None:
        """同 md5 复用: ref_count +1 不新增行, messages_json 回填既有 file_record 的 id"""
        file_repo = FileRecordRepository(db_session)
        existing = await file_repo.insert(
            uploader="x",
            file_name="old.jpg",
            file_size_kb=5,
            file_md5="dup",
            ref_count=1,
            file_key="oldkey",
            download_url="https://x.myqcloud.com/oldkey",
            upload_source=2,
            upload_status=3,
            file_type="jpg",
            business_module="chat-image",
        )
        existing_id = existing.id

        messages_by_date: Dict[date, List[Dict[str, Any]]] = {date(2026, 8, 3): [_image_message("m2", md5sum="dup")]}
        image_metas: Dict[str, ChatImageMeta] = {
            "m2": ChatImageMeta(
                md5sum="dup",
                filesize_kb=5,
                file_name="m2.jpg",
                access_url="https://x.myqcloud.com/oldkey",
                file_key="oldkey",
            )
        }

        persister = ChatPersister(_make_session_factory(db_session))
        await persister.persist_by_date(
            messages_by_date=messages_by_date,
            last_seq=100,
            image_metas=image_metas,
        )

        # persist_by_date 用独立短 session 提交; db_session 的 identity map 仍缓存 insert 时的 existing (ref_count=1),
        # 过期后重新查 DB 才能看到短 session 写入的 ref_count=2
        db_session.expire_all()
        reused = await file_repo.find_by_md5("dup")
        assert reused is not None
        assert reused.id == existing_id
        assert reused.ref_count == 2

        chat_repo = ChatRecordRepository(db_session)
        record = await chat_repo.get_by_date_and_room("2026-08-03", "r1")
        assert record is not None
        msg = record.messages_json[0]
        assert msg["file_record_id"] == existing_id
        assert msg["image_url"] == "https://x.myqcloud.com/oldkey"

    async def test_image_metas_none_skips_image_registration(self, db_session: AsyncSession) -> None:
        """image_metas=None: 纯文本消息正常持久化, 不登记任何 file_record"""
        messages_by_date: Dict[date, List[Dict[str, Any]]] = {
            date(2026, 8, 3): [
                {
                    "msgid": "t1",
                    "msgtype": "text",
                    "roomid": "r1",
                    "from_user": "u1",
                    "msgtime": 1699000000000,
                    "content": "hello",
                    "sender_type": 1,
                }
            ]
        }

        persister = ChatPersister(_make_session_factory(db_session))
        date_counts = await persister.persist_by_date(
            messages_by_date=messages_by_date,
            last_seq=100,
            image_metas=None,
        )
        assert date_counts == {date(2026, 8, 3): 1}

        chat_repo = ChatRecordRepository(db_session)
        record = await chat_repo.get_by_date_and_room("2026-08-03", "r1")
        assert record is not None
        msg = record.messages_json[0]
        assert msg["msgtype"] == "text"
        assert msg.get("file_record_id") is None
        assert msg.get("image_url") is None

        file_repo = FileRecordRepository(db_session)
        assert await file_repo.find_by_md5("t1") is None
        assert await file_repo.find_by_md5("nonexistent-md5") is None
