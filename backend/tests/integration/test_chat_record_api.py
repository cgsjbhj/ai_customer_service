#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record_api.py
# @Author: 金松
# @Date: 2026/7/16
# @Desc: 群聊记录 API 集成测试 — 覆盖 from_user_name 字段

from datetime import date
from typing import Any, Dict

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay


def _make_message(
    msgid: str = "msg-1",
    from_user: str = "user_a",
    from_user_name: str = "用户A",
    msgtype: str = "text",
    content: str = "hello",
    msgtime: int = 1_750_000_000,
) -> Dict[str, Any]:
    """构造一条 messages_json 中的消息体"""
    msg: Dict[str, Any] = {
        "msgid": msgid,
        "from_user": from_user,
        "from_user_name": from_user_name,
        "msgtype": msgtype,
        "content": content,
        "msgtime": msgtime,
    }
    return msg


@pytest.mark.usefixtures("db_session")
class TestChatRecordFromUserName:
    """GET /chat-records/messages — from_user_name 响应字段"""

    async def _setup_data(
        self,
        db_session: AsyncSession,
    ) -> str:
        """插入测试数据，返回 roomid"""
        roomid = "wr_test_room_001"
        collect_date = date(2026, 6, 15)

        record = ChatRecordDay(
            collect_date=collect_date,
            roomid=roomid,
            room_name="测试群",
            message_count=3,
            messages_json=[
                _make_message(msgid="m1", from_user="bot1", from_user_name="接单助理6号"),
                _make_message(msgid="m2", from_user="cust_a", from_user_name="客户甲"),
                _make_message(msgid="m3", from_user="staff_b", from_user_name="员工乙"),
            ],
        )
        db_session.add(record)
        await db_session.commit()
        return roomid

    async def test_from_user_name_present_in_response(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """响应中包含 from_user_name 字段且值正确"""
        roomid = await self._setup_data(db_session)

        response = await auth_client.get(
            "/chat-records/messages",
            params={"collect_date": "2026-06-15", "roomid": roomid, "page_size": 0},
        )
        assert response.status_code == 200
        data = response.json()
        messages = data["data"]["messages"]
        assert len(messages) == 3

        # 验证 from_user_name 字段存在且值正确
        name_map = {m["from_user"]: m["from_user_name"] for m in messages}
        assert name_map["bot1"] == "接单助理6号"
        assert name_map["cust_a"] == "客户甲"
        assert name_map["staff_b"] == "员工乙"

    async def test_from_user_preserved(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """from_user 字段保持原始 userid 不变"""
        roomid = await self._setup_data(db_session)

        response = await auth_client.get(
            "/chat-records/messages",
            params={"collect_date": "2026-06-15", "roomid": roomid, "page_size": 0},
        )
        data = response.json()
        messages = data["data"]["messages"]

        user_ids = {m["from_user"] for m in messages}
        assert user_ids == {"bot1", "cust_a", "staff_b"}

    async def test_from_user_name_none_when_missing(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """历史消息（无 from_user_name 字段）返回 None"""
        roomid = "wr_test_room_002"
        collect_date = date(2026, 6, 14)

        record = ChatRecordDay(
            collect_date=collect_date,
            roomid=roomid,
            room_name="历史群",
            message_count=1,
            messages_json=[
                {
                    "msgid": "old-msg",
                    "from_user": "legacy_user",
                    "msgtype": "text",
                    "content": "old message",
                    "msgtime": 1_750_000_000,
                }
            ],
        )
        db_session.add(record)
        await db_session.commit()

        response = await auth_client.get(
            "/chat-records/messages",
            params={"collect_date": "2026-06-14", "roomid": roomid, "page_size": 0},
        )
        data = response.json()
        messages = data["data"]["messages"]
        assert len(messages) == 1
        assert messages[0]["from_user_name"] is None
        assert messages[0]["from_user"] == "legacy_user"

    async def test_empty_messages_when_no_record(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """不存在的日期+roomid 返回空列表"""
        response = await auth_client.get(
            "/chat-records/messages",
            params={
                "collect_date": "2025-01-01",
                "roomid": "nonexistent",
                "page_size": 0,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["data"]["messages"] == []
        assert data["data"]["message_count"] == 0
