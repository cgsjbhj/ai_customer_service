#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record_api.py
# @Author: 金松
# @Date: 2026/7/16
# @Desc: 群聊记录 API 集成测试 — 覆盖 from_user_name 字段

import base64
from datetime import date, timedelta
from io import BytesIO
from typing import Any, Dict, List

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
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


@pytest.mark.usefixtures("db_session")
class TestChatRecordExport:
    """POST /chat-records/export — 群聊记录 Excel 导出"""

    @staticmethod
    async def _export_rows(auth_client: AsyncClient, payload: Dict[str, Any]) -> List[tuple]:
        """调用导出接口并读回 xlsx 全部行（含表头）"""
        response = await auth_client.post("/chat-records/export", json=payload)
        assert response.status_code == 200
        body = response.json()
        assert body["code"] == 0
        data = body["data"]
        assert set(data) == {"filename", "content_base64"}
        decoded = base64.b64decode(data["content_base64"])
        wb = load_workbook(BytesIO(decoded))
        return list(wb.active.iter_rows(values_only=True))

    async def test_export_all_groups_all_messages(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """当日 3 个群全部消息一次性导出，序号跨群连续、列格式化正确"""
        collect_date = date(2026, 8, 8)
        groups = [(f"wr_export_00{i}", i) for i in (1, 2, 3)]  # roomid, 消息数
        for roomid, count in groups:
            db_session.add(
                ChatRecordDay(
                    collect_date=collect_date,
                    roomid=roomid,
                    room_name=f"导出群-{roomid}",
                    message_count=count,
                    messages_json=[
                        {
                            "msgid": f"{roomid}-m{j}",
                            "from_user": f"user_{j}",
                            "from_user_name": f"用户{j}",
                            "msgtype": "text",
                            "content": f"内容{j}",
                            "msgtime": 1_750_000_000,
                            "sender_type": j % 3 + 1,
                        }
                        for j in range(count)
                    ],
                )
            )
        await db_session.commit()

        response = await auth_client.post("/chat-records/export", json={"collect_date": "2026-08-08"})
        assert response.status_code == 200
        body = response.json()
        assert body["code"] == 0
        assert body["data"]["filename"] == "chat_records_2026-08-08.xlsx"

        decoded = base64.b64decode(body["data"]["content_base64"])
        wb = load_workbook(BytesIO(decoded))
        rows = list(wb.active.iter_rows(values_only=True))
        assert len(rows) == 1 + 6  # 表头 + 1+2+3 条消息
        assert rows[0] == (
            "序号",
            "群名称",
            "采集日期",
            "发送人",
            "发送人类型",
            "发送内容",
            "消息时间",
        )
        assert [row[0] for row in rows[1:]] == [1, 2, 3, 4, 5, 6]  # 序号跨群连续
        assert rows[1][2] == "2026-08-08"

    async def test_export_no_data_only_header(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """指定日期无数据时仅表头、无数据行，仍 code=0"""
        rows = await self._export_rows(auth_client, {"collect_date": "2025-01-01"})
        assert len(rows) == 1
        assert rows[0] == (
            "序号",
            "群名称",
            "采集日期",
            "发送人",
            "发送人类型",
            "发送内容",
            "消息时间",
        )

    async def test_export_empty_collect_date_defaults_yesterday(
        self,
        auth_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """collect_date 空串默认前一天，导出前一天的数据"""
        yesterday = date.today() - timedelta(days=1)
        db_session.add(
            ChatRecordDay(
                collect_date=yesterday,
                roomid="wr_yesterday",
                room_name="昨日群",
                message_count=1,
                messages_json=[
                    {
                        "msgid": "y-m1",
                        "from_user": "y_user",
                        "from_user_name": "昨日用户",
                        "msgtype": "image",
                        "image_url": "https://cos.example.com/y.jpg",
                        "msgtime": 1_750_000_000,
                        "sender_type": 3,
                    }
                ],
            )
        )
        await db_session.commit()

        response = await auth_client.post("/chat-records/export", json={"collect_date": ""})
        assert response.status_code == 200
        body = response.json()
        assert body["code"] == 0
        assert body["data"]["filename"] == f"chat_records_{yesterday.isoformat()}.xlsx"

        decoded = base64.b64decode(body["data"]["content_base64"])
        wb = load_workbook(BytesIO(decoded))
        rows = list(wb.active.iter_rows(values_only=True))
        assert len(rows) == 2
        assert rows[1][1] == "昨日群"
        assert rows[1][4] == "客户"
        assert rows[1][5] == "https://cos.example.com/y.jpg"

    async def test_export_requires_auth(self, db_client: AsyncClient) -> None:
        """未携带登录凭证调用导出接口被拒绝 (401)"""
        response = await db_client.post("/chat-records/export", json={"collect_date": "2026-08-08"})
        assert response.status_code == 401
