#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_api.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析员工时效端点集成测试

from datetime import date, datetime, timezone

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_analysis_report import ChatAnalysisReport


async def test_staff_timeliness_returns_coverage_and_filters_department(
    auth_client: AsyncClient, db_session: AsyncSession
) -> None:
    """
    员工时效端点应返回覆盖摘要、特殊分组，并仅过滤部门分组。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    report_date = date(2026, 8, 1)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="a" * 64,
            scan_window_start=datetime(2026, 8, 1, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 2, tzinfo=timezone.utc),
            staff_snapshot_json={
                "coverage": {
                    "total_event_count": 5,
                    "assigned_staff_event_count": 2,
                    "unmatched_staff_event_count": 1,
                    "bot_event_count": 1,
                    "unanswered_event_count": 1,
                },
                "departments": [
                    {
                        "department_id": 1,
                        "department_name": "客服部",
                        "staffs": [
                            {
                                "staff_id": 11,
                                "staff_name": "张三",
                                "buckets": {"under_1": 1},
                            }
                        ],
                    },
                    {
                        "department_id": 2,
                        "department_name": "售后部",
                        "staffs": [
                            {
                                "staff_id": 12,
                                "staff_name": "李四",
                                "buckets": {"5_15": 1},
                            }
                        ],
                    },
                ],
                "unassigned_department_staffs": [{"staff_id": 13, "staff_name": "王五", "buckets": {"1_5": 1}}],
                "unmatched_responders": [
                    {
                        "staff_id": None,
                        "staff_name": None,
                        "responder_wx_user_id": "former-staff",
                        "buckets": {"1_5": 1},
                    }
                ],
            },
        )
    )
    await db_session.commit()

    response = await auth_client.post(
        "/chat-analysis/staff-timeliness",
        json={
            "report_date": report_date.isoformat(),
            "time_slot": "day",
            "department_id": 1,
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["coverage"]["total_event_count"] == 5
    assert data["coverage"]["unmatched_staff_event_count"] == 1
    assert [department["department_id"] for department in data["departments"]] == [1]
    assert data["unassigned_department_staffs"][0]["staff_name"] == "王五"
    assert data["unmatched_responders"][0]["responder_wx_user_id"] == "former-staff"


async def test_staff_timeliness_supports_legacy_snapshot(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    旧报告快照缺少覆盖字段时，端点应返回零值默认摘要。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    report_date = date(2026, 8, 2)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="b" * 64,
            scan_window_start=datetime(2026, 8, 2, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 3, tzinfo=timezone.utc),
            staff_snapshot_json={"departments": []},
        )
    )
    await db_session.commit()

    response = await auth_client.post(
        "/chat-analysis/staff-timeliness",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == {
        "coverage": {
            "total_event_count": 0,
            "assigned_staff_event_count": 0,
            "unmatched_staff_event_count": 0,
            "bot_event_count": 0,
            "unanswered_event_count": 0,
        },
        "departments": [],
        "unassigned_department_staffs": [],
        "unmatched_responders": [],
    }
