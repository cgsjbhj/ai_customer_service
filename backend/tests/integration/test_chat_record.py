#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 群聊记录读取端点集成测试 — 图片资产字段 (image_url / file_record_id) 透传

from datetime import date
from typing import Any, Dict

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay


def _make_image_message(
    msgid: str = "img-1",
    from_user: str = "user_a",
    msgtime: int = 1_750_000_000,
    image_url: str = "https://cos.example.com/msg-1.jpg",
    file_record_id: int = 42,
) -> Dict[str, Any]:
    """构造一条含图片资产字段的 image 消息体"""
    msg: Dict[str, Any] = {
        "msgid": msgid,
        "from_user": from_user,
        "msgtype": "image",
        "sdkfileid": "sdkfileid-1",
        "image_url": image_url,
        "file_record_id": file_record_id,
        "msgtime": msgtime,
        "sender_type": 0,
    }
    return msg


def _make_text_message(
    msgid: str = "txt-1",
    from_user: str = "user_b",
    content: str = "hello",
    msgtime: int = 1_750_000_000,
) -> Dict[str, Any]:
    """构造一条不含图片资产字段的 text 消息体"""
    msg: Dict[str, Any] = {
        "msgid": msgid,
        "from_user": from_user,
        "msgtype": "text",
        "content": content,
        "msgtime": msgtime,
        "sender_type": 0,
    }
    return msg


@pytest.mark.usefixtures("db_session")
class TestChatRecordImagePassthrough:
    """GET /chat-records/messages — image_url / file_record_id 字段透传"""

    async def _fetch_messages(
        self,
        auth_client: AsyncClient,
        collect_date: str,
        roomid: str,
    ) -> Any:
        """调用读取端点并返回 messages 数组"""
        response = await auth_client.get(
            "/chat-records/messages",
            params={"collect_date": collect_date, "roomid": roomid, "page_size": 0},
        )
        assert response.status_code == 200
        return response.json()["data"]["messages"]

    async def test_image_message_passthrough(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """image 消息透传 image_url 与 file_record_id 两个字段"""
        roomid = "wr_img_room_001"
        record = ChatRecordDay(
            collect_date=date(2026, 7, 20),
            roomid=roomid,
            room_name="图片群",
            message_count=1,
            messages_json=[
                _make_image_message(
                    msgid="img-1",
                    image_url="https://cos.example.com/a.jpg",
                    file_record_id=42,
                )
            ],
        )
        db_session.add(record)
        await db_session.commit()

        messages = await self._fetch_messages(auth_client, "2026-07-20", roomid)
        assert len(messages) == 1
        assert messages[0]["msgtype"] == "image"
        assert messages[0]["image_url"] == "https://cos.example.com/a.jpg"
        assert messages[0]["file_record_id"] == 42

    async def test_legacy_image_message_fields_none(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """历史无图 image 消息 (无 image_url / file_record_id) 两字段为 None"""
        roomid = "wr_img_room_002"
        record = ChatRecordDay(
            collect_date=date(2026, 7, 19),
            roomid=roomid,
            room_name="历史图群",
            message_count=1,
            messages_json=[
                {
                    "msgid": "legacy-img",
                    "from_user": "user_c",
                    "msgtype": "image",
                    "sdkfileid": "sdkfileid-old",
                    "msgtime": 1_750_000_000,
                    "sender_type": 0,
                }
            ],
        )
        db_session.add(record)
        await db_session.commit()

        messages = await self._fetch_messages(auth_client, "2026-07-19", roomid)
        assert len(messages) == 1
        assert messages[0]["msgtype"] == "image"
        assert messages[0]["image_url"] is None
        assert messages[0]["file_record_id"] is None

    async def test_text_message_fields_none(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """text 消息 (无 image_url / file_record_id) 两字段为 None"""
        roomid = "wr_txt_room_001"
        record = ChatRecordDay(
            collect_date=date(2026, 7, 18),
            roomid=roomid,
            room_name="文本群",
            message_count=1,
            messages_json=[_make_text_message(msgid="txt-1", content="hello")],
        )
        db_session.add(record)
        await db_session.commit()

        messages = await self._fetch_messages(auth_client, "2026-07-18", roomid)
        assert len(messages) == 1
        assert messages[0]["msgtype"] == "text"
        assert messages[0]["image_url"] is None
        assert messages[0]["file_record_id"] is None
