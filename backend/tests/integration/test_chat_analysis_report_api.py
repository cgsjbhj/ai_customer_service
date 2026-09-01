#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_api.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告端点集成测试（双轨员工时效 + 模块状态）

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport

_SHARE_SERVICE = "app.api.endpoints.chat_analysis_report.ChatReportShareService"


async def test_staff_timeliness_returns_dual_track_and_filters_mode(
    auth_client: AsyncClient, db_session: AsyncSession
) -> None:
    """
    员工时效端点返回独占/共享双轨 + 未匹配；mode=shared 时清空独占轨。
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
                "exclusive": {
                    "coverage": {
                        "total_event_count": 3,
                        "answered_count": 2,
                        "miss_count": 1,
                        "bot_event_count": 0,
                        "unmatched_staff_event_count": 0,
                    },
                    "departments": [
                        {
                            "department_id": 1,
                            "department_name": "客服部",
                            "staffs": [
                                {
                                    "staff_id": 11,
                                    "staff_name": "张三",
                                    "replied_room_count": 2,
                                    "message_count": 20,
                                    "avg_reply_seconds": 120.0,
                                    "timeout_count": 0,
                                    "timeout_rate": 0.0,
                                    "miss_count": 1,
                                }
                            ],
                        }
                    ],
                    "unassigned_department_staffs": [],
                },
                "shared": {
                    "coverage": {
                        "total_event_count": 2,
                        "individual_contrib_count": 1,
                        "team_miss_count": 1,
                        "bot_event_count": 0,
                        "unmatched_staff_event_count": 0,
                    },
                    "team": {
                        "first_response_p50_seconds": 60.0,
                        "first_response_p90_seconds": 60.0,
                        "team_miss_count": 1,
                        "team_miss_rate": 0.5,
                    },
                    "individual_contrib": [
                        {
                            "staff_id": 12,
                            "staff_name": "李四",
                            "first_response_count": 1,
                            "replied_room_count": 1,
                            "message_count": 5,
                        }
                    ],
                },
                "unmatched_responders": [
                    {"responder_wx_user_id": "former", "replied_room_count": 1, "reply_count": 1, "message_count": 0}
                ],
            },
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/staff-timeliness",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["exclusive"]["coverage"]["total_event_count"] == 3
    assert data["exclusive"]["departments"][0]["staffs"][0]["replied_room_count"] == 2
    assert data["shared"]["team"]["team_miss_rate"] == 0.5
    assert data["unmatched_responders"][0]["responder_wx_user_id"] == "former"

    # mode=shared → 清空独占轨
    resp2 = await auth_client.post(
        "/chat-analysis/staff-timeliness",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "mode": "shared"},
    )
    data2 = resp2.json()["data"]
    assert data2["shared"]["team"]["team_miss_rate"] == 0.5
    assert data2["exclusive"]["departments"] == []
    assert data2["exclusive"]["coverage"]["total_event_count"] == 0


async def test_module_status_flags(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    module-status 按各模块 JSON 非空返回布尔标记。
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
            source_fingerprint="c" * 64,
            scan_window_start=datetime(2026, 8, 2, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 3, tzinfo=timezone.utc),
            overview_json={"timeout_count": 1, "unanswered_count": 0, "avg_reply_seconds": 100.0},
            behavior_analysis_json={"x": 1},
            staff_snapshot_json={
                "exclusive": {"departments": [{"department_id": 1, "staffs": []}]},
                "shared": {},
                "unmatched_responders": [],
            },
            demand_analysis_json=None,
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/module-status",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["overview"] is True
    assert data["behavior"] is True
    assert data["staff_timeliness"] is True
    assert data["demand"] is False
    assert "sentiment" not in data
    assert "risk" not in data
    assert "segmentation" not in data
    assert data["timeout"] is True


async def test_module_status_and_overview_night_slot(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    night（凌晨）时段报告可正常查询 module-status 与 overview。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    report_date = date(2026, 8, 3)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="night",
            status="succeeded",
            source_fingerprint="d" * 64,
            scan_window_start=datetime(2026, 8, 3, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 4, tzinfo=timezone.utc),
            overview_json={"timeout_count": 0, "unanswered_count": 1, "avg_reply_seconds": 45.0},
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/module-status",
        json={"report_date": report_date.isoformat(), "time_slot": "night"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["overview"] is True

    resp = await auth_client.post(
        "/chat-analysis/overview",
        json={"report_date": report_date.isoformat(), "time_slot": "night"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["avg_reply_seconds"] == 45.0


async def test_group_reply_stats_returns_items(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    员工群回复统计端点返回四列数据 + 部门字段；旧版 JSON（无部门字段）落默认值不报错。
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
            group_reply_stats_json={
                "items": [
                    {
                        "responder_wx_user_id": "wx-a",
                        "staff_name": "张三",
                        "department_id": 101,
                        "department_name": "交付服务组",
                        "replied_room_count": 3,
                        "message_count": 42,
                    },
                    {
                        # 旧版 JSON：无部门字段（历史数据兼容）
                        "responder_wx_user_id": "wx-b",
                        "staff_name": "-",
                        "replied_room_count": 1,
                        "message_count": 7,
                    },
                ]
            },
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/group-reply-stats",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert len(items) == 2
    assert items[0]["responder_wx_user_id"] == "wx-a"
    assert items[0]["staff_name"] == "张三"
    assert items[0]["department_id"] == 101
    assert items[0]["department_name"] == "交付服务组"
    assert items[0]["replied_room_count"] == 3
    assert items[0]["message_count"] == 42
    # 历史数据：缺部门字段 → 默认空值
    assert items[1]["department_id"] is None
    assert items[1]["department_name"] == ""


async def test_group_reply_stats_empty_when_report_missing(auth_client: AsyncClient) -> None:
    """
    报告不存在时返回空列表而非 404。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :return: None
    :rtype: None
    """
    resp = await auth_client.post(
        "/chat-analysis/group-reply-stats",
        json={"report_date": "2026-08-03", "time_slot": "evening"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["items"] == []


async def test_share_report_returns_url(auth_client: AsyncClient) -> None:
    """
    分享端点签发链接并返回。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :return: None
    :rtype: None
    """
    with patch(_SHARE_SERVICE) as service_cls:
        service = service_cls.return_value
        service.create_or_reuse = AsyncMock(return_value=("https://bk.cos.ap-gz.myqcloud.com/x.html", False))
        resp = await auth_client.post(
            "/chat-analysis/share",
            json={"report_date": "2026-08-02", "time_slot": "day"},
        )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["share_url"] == "https://bk.cos.ap-gz.myqcloud.com/x.html"
    assert data["reused"] is False
    service.create_or_reuse.assert_awaited_once_with("2026-08-02", "day")


async def test_share_report_not_generated_returns_business_error(auth_client: AsyncClient) -> None:
    """
    报告未生成时分享端点返回业务错误（404 + code=1004）。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :return: None
    :rtype: None
    """
    with patch(_SHARE_SERVICE) as service_cls:
        service = service_cls.return_value
        service.create_or_reuse = AsyncMock(
            side_effect=AppException(code=ErrorCode.NOT_FOUND, message="报告尚未生成成功，无法分享", status_code=404)
        )
        resp = await auth_client.post(
            "/chat-analysis/share",
            json={"report_date": "2026-08-02", "time_slot": "day"},
        )
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == ErrorCode.NOT_FOUND


async def test_share_push_returns_url_and_triggers_push(auth_client: AsyncClient) -> None:
    """
    分享推送端点签发链接并触发企微推送（推送结果不影响响应）。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :return: None
    :rtype: None
    """
    with patch(_SHARE_SERVICE) as service_cls:
        service = service_cls.return_value
        service.create_or_reuse = AsyncMock(return_value=("https://bk.cos.ap-gz.myqcloud.com/y.html", True))
        service.send_share_push = AsyncMock()
        resp = await auth_client.post(
            "/chat-analysis/share/push",
            json={"report_date": "2026-08-02", "time_slot": "evening"},
        )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["share_url"] == "https://bk.cos.ap-gz.myqcloud.com/y.html"
    assert data["reused"] is True
    service.send_share_push.assert_awaited_once_with(
        "2026-08-02", "evening", "https://bk.cos.ap-gz.myqcloud.com/y.html"
    )


async def test_monthly_dates_returns_succeeded_months(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    月报日期列表端点：仅返回 succeeded 的 month 槽行为 (月份, 月末日期)，倒序。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """

    def _mk(d: date, slot: str, status_str: str) -> ChatAnalysisReport:
        return ChatAnalysisReport(
            report_date=d,
            time_slot=slot,
            status=status_str,
            source_fingerprint=f"f-{d.isoformat()}-{slot}",
            scan_window_start=datetime(2026, 8, 1, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 9, 1, tzinfo=timezone.utc),
        )

    db_session.add_all(
        [
            _mk(date(2026, 8, 31), "month", "succeeded"),
            _mk(date(2026, 7, 31), "month", "succeeded"),
            _mk(date(2026, 6, 30), "month", "failed"),  # 非成功不入列
            _mk(date(2026, 8, 30), "day", "succeeded"),  # 日报槽不入列
        ]
    )
    await db_session.commit()

    resp = await auth_client.post("/chat-analysis/monthly-dates")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data == [
        {"report_month": "2026-08", "report_date": "2026-08-31"},
        {"report_month": "2026-07", "report_date": "2026-07-31"},
    ]


async def test_monthly_dates_empty(auth_client: AsyncClient) -> None:
    """
    无月报时返回空列表而非报错。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :return: None
    :rtype: None
    """
    resp = await auth_client.post("/chat-analysis/monthly-dates")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


# ─ 月报超时会话清单（仅 day 槽）+ Excel 导出 ────────────────────────


async def _seed_month_fixture(db_session: AsyncSession) -> None:
    """
    造数：2026-08 月报行 + 两日 day/evening 槽超时与未回复事件。

    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    cst = timezone(timedelta(hours=8))
    db_session.add(
        ChatAnalysisReport(
            report_date=date(2026, 8, 31),
            time_slot="month",
            status="succeeded",
            source_fingerprint="f" * 64,
            scan_window_start=datetime(2026, 8, 1, tzinfo=cst),
            scan_window_end=datetime(2026, 9, 1, tzinfo=cst),
            prompt_version="monthly",
        )
    )
    events = [
        # day 槽：超时 + 未回复（清单应含）
        ChatAnalysisReplyEvent(
            report_date=date(2026, 8, 1),
            time_slot="day",
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c1",
            question_msgid="q-day-timeout",
            question_msgtime=1_754_000_000_000,
            reply_msgid="r1",
            reply_duration_seconds=1200,
            is_timeout=True,
            bucket="over_30",
        ),
        ChatAnalysisReplyEvent(
            report_date=date(2026, 8, 2),
            time_slot="day",
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c2",
            question_msgid="q-day-unanswered",
            question_msgtime=1_754_100_000_000,
            bucket="unanswered",
        ),
        # evening 槽超时（清单应排除）与 day 槽正常回复（应排除）
        ChatAnalysisReplyEvent(
            report_date=date(2026, 8, 1),
            time_slot="evening",
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c3",
            question_msgid="q-evening-timeout",
            question_msgtime=1_754_200_000_000,
            reply_msgid="r3",
            reply_duration_seconds=999,
            is_timeout=True,
            bucket="over_30",
        ),
        ChatAnalysisReplyEvent(
            report_date=date(2026, 8, 2),
            time_slot="day",
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c4",
            question_msgid="q-day-normal",
            question_msgtime=1_754_300_000_000,
            reply_msgid="r4",
            reply_duration_seconds=30,
            is_timeout=False,
            bucket="15_30",
        ),
    ]
    db_session.add_all(events)
    await db_session.flush()


async def test_monthly_timeout_conversations_day_slot_only(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """月度清单仅含 day 槽超时/未回复，按等待时长降序、未回复置后。"""
    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations",
        json={"report_month": "2026-08", "page": 1, "page_size": 20},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["total"] == 2
    assert [i["question_msgid"] for i in payload["items"]] == ["q-day-timeout", "q-day-unanswered"]


async def test_monthly_timeout_conversations_pagination(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """分页参数生效，total 不变。"""
    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations",
        json={"report_month": "2026-08", "page": 2, "page_size": 1},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["total"] == 2
    assert [i["question_msgid"] for i in payload["items"]] == ["q-day-unanswered"]


async def test_monthly_timeout_conversations_month_missing_404(
    auth_client: AsyncClient, db_session: AsyncSession
) -> None:
    """月报不存在时返回 404 业务错误，不执行查询。"""
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations",
        json={"report_month": "2026-07", "page": 1, "page_size": 20},
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == ErrorCode.NOT_FOUND


async def test_monthly_timeout_conversations_invalid_month_422(
    auth_client: AsyncClient, db_session: AsyncSession
) -> None:
    """report_month 非 YYYY-MM 结构时参数校验失败。"""
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations",
        json={"report_month": "2026/08", "page": 1, "page_size": 20},
    )
    assert resp.status_code == 422


async def test_monthly_timeout_conversations_export(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """月度导出返回 xlsx base64，表头与日报一致、仅含 day 槽超时/未回复。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations/export",
        json={"report_month": "2026-08"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["filename"] == "timeout_conversations_2026-08_day.xlsx"
    rows = list(load_workbook(BytesIO(base64.b64decode(payload["content_base64"]))).active.iter_rows(values_only=True))
    assert rows[0] == ("群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时")
    assert len(rows) == 3  # 表头 + 2 条 day 槽记录


async def test_monthly_timeout_export_month_missing_404(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """导出端点同样校验月报存在性。"""
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations/export",
        json={"report_month": "2026-06"},
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == ErrorCode.NOT_FOUND
