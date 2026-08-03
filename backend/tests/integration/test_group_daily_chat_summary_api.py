#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_group_daily_chat_summary_api.py
# @Author: 测试
# @Date: 2026/7/30
# @Desc: 群日聊天运营摘要 API 集成测试 — 覆盖 dates/list/detail 三端点的正向与异常路径

from datetime import date
from typing import Any, Dict, List

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.group_daily_chat_summary import GroupDailyChatSummary


def _summary_payload(
    overview: str = "今日整体平稳",
    risk_level: str = "low",
    evidence_id: str = "m1",
) -> Dict[str, Any]:
    """构造持久化到 summary_json 的结构。"""
    return {
        "overview": overview,
        "customer_issues": [
            {
                "title": "发货延迟",
                "detail": "客户询问订单状态",
                "priority": "high",
                "evidence_message_ids": [evidence_id],
            },
        ],
        "service_actions": [
            {
                "action": "安抚客户",
                "outcome": "客户接受",
                "evidence_message_ids": [evidence_id],
            },
        ],
        "follow_ups": [
            {
                "item": "跟进物流",
                "priority": "medium",
                "evidence_message_ids": [evidence_id],
            },
        ],
        "risks": [
            {
                "description": "存在退单风险",
                "level": risk_level,
                "evidence_message_ids": [evidence_id],
            },
        ],
    }


def _make_chat_record(
    collect_date: date,
    roomid: str,
    messages: List[Dict[str, Any]],
    room_name: str = "测试群",
) -> ChatRecordDay:
    """构造 ChatRecordDay 源数据。"""
    return ChatRecordDay(
        collect_date=collect_date,
        roomid=roomid,
        room_name=room_name,
        message_count=len(messages),
        messages_json=messages,
    )


@pytest.mark.usefixtures("db_session")
class TestListSummaryDates:
    """POST /chat-summaries/dates — 可选日期列表"""

    async def test_returns_dates_with_succeeded_summary(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """存在成功摘要的日期被返回"""
        db_session.add(
            GroupDailyChatSummary(
                collect_date=date(2026, 7, 20),
                roomid="r1",
                room_name="g",
                source_message_count=1,
                source_fingerprint="fp1",
                summary_json=_summary_payload(),
                status="succeeded",
                prompt_version="v1",
            )
        )
        db_session.add(
            GroupDailyChatSummary(
                collect_date=date(2026, 7, 21),
                roomid="r2",
                room_name="g",
                source_message_count=1,
                source_fingerprint="fp2",
                summary_json=None,
                status="failed",
                prompt_version="v1",
            )
        )
        await db_session.commit()

        response = await auth_client.post("/chat-summaries/dates")
        assert response.status_code == 200
        body = response.json()
        assert body["code"] == 0
        assert body["data"] == ["2026-07-20"]

    async def test_returns_empty_when_no_data(self, auth_client: AsyncClient) -> None:
        """无数据返回空列表"""
        response = await auth_client.post("/chat-summaries/dates")
        assert response.status_code == 200
        assert response.json()["data"] == []


@pytest.mark.usefixtures("db_session")
class TestListSummaries:
    """POST /chat-summaries/list — 分页列表"""

    async def test_returns_items_and_total(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """正确返回指定日期的成功摘要列表"""
        db_session.add(
            GroupDailyChatSummary(
                collect_date=date(2026, 7, 20),
                roomid="room_a",
                room_name="群A",
                source_message_count=5,
                source_fingerprint="fp",
                summary_json=_summary_payload(risk_level="high"),
                status="succeeded",
                prompt_version="v1",
            )
        )
        await db_session.commit()

        response = await auth_client.post(
            "/chat-summaries/list",
            json={"collect_date": "2026-07-20", "page": 1, "page_size": 10},
        )
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 1
        assert data["items"][0]["roomid"] == "room_a"
        assert data["items"][0]["highest_risk_level"] == "high"
        assert data["items"][0]["overview"] == "今日整体平稳"

    async def test_invalid_page_size_rejected(self, auth_client: AsyncClient) -> None:
        """非法 page_size 返回 422 业务错误"""
        response = await auth_client.post(
            "/chat-summaries/list",
            json={"collect_date": "2026-07-20", "page": 1, "page_size": 7},
        )
        assert response.status_code == 422
        assert response.json()["code"] != 0

    async def test_default_date_when_collect_date_missing(self, auth_client: AsyncClient) -> None:
        """缺省 collect_date 时使用昨天且不报错"""
        response = await auth_client.post(
            "/chat-summaries/list",
            json={"page": 1, "page_size": 10},
        )
        assert response.status_code == 200
        assert response.json()["code"] == 0


@pytest.mark.usefixtures("db_session")
class TestSummaryDetail:
    """POST /chat-summaries/detail — 摘要详情及证据"""

    async def _setup(
        self,
        db_session: AsyncSession,
        status: str = "succeeded",
        summary_json: Dict[str, Any] = None,
    ) -> str:
        """构造摘要 + 源聊天记录, 返回 roomid"""
        target_date = date(2026, 7, 20)
        roomid = "room_detail"
        db_session.add(
            GroupDailyChatSummary(
                collect_date=target_date,
                roomid=roomid,
                room_name="详情群",
                source_message_count=2,
                source_fingerprint="fp",
                summary_json=(summary_json if summary_json is not None else _summary_payload()),
                status=status,
                prompt_version="v1",
            )
        )
        db_session.add(
            _make_chat_record(
                target_date,
                roomid,
                [
                    {
                        "msgid": "m1",
                        "from_user": "cust",
                        "from_user_name": "客户",
                        "msgtype": "text",
                        "content": "我的订单呢",
                        "msgtime": 1_750_000_000_000,
                        "sender_type": 0,
                    },
                    {
                        "msgid": "m2",
                        "from_user": "bot",
                        "from_user_name": "客服",
                        "msgtype": "text",
                        "content": "马上帮您查",
                        "msgtime": 1_750_000_001_000,
                        "sender_type": 1,
                    },
                ],
            )
        )
        await db_session.commit()
        return roomid

    async def test_returns_detail_with_evidence(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """成功摘要返回详情及证据消息"""
        roomid = await self._setup(db_session)
        response = await auth_client.post(
            "/chat-summaries/detail",
            json={"collect_date": "2026-07-20", "roomid": roomid},
        )
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["roomid"] == roomid
        assert data["summary"]["overview"] == "今日整体平稳"
        evidence_ids = {item["msgid"] for item in data["evidence"]}
        assert "m1" in evidence_ids
        # 仅返回真实存在的证据
        assert all(item["msgid"] != "unknown" for item in data["evidence"])

    async def test_returns_404_when_not_succeeded(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """摘要非 succeeded 返回 404"""
        roomid = await self._setup(db_session, status="failed", summary_json={"overview": ""})
        response = await auth_client.post(
            "/chat-summaries/detail",
            json={"collect_date": "2026-07-20", "roomid": roomid},
        )
        assert response.status_code == 404
        assert response.json()["code"] != 0

    async def test_returns_404_when_missing(self, auth_client: AsyncClient) -> None:
        """不存在的摘要返回 404"""
        response = await auth_client.post(
            "/chat-summaries/detail",
            json={"collect_date": "2026-07-20", "roomid": "absent"},
        )
        assert response.status_code == 404
