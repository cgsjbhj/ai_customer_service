#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_api.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告端点集成测试（双轨员工时效 + 模块状态）

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.models.department import Department
from app.models.room import Room
from app.models.staff import Staff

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
    module-status 按各模块 JSON 非空返回布尔标记；demand 恢复为信号（内容级判定）。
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
            requirement_analysis_json=None,
            demand_analysis_json={
                "topics": [],
                "demands": [{"category": "order", "title": "催发货", "detail": "d", "evidence_message_ids": ["m1"]}],
                "top_questions": [],
            },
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
    assert data["requirement"] is False
    assert data["demand"] is True
    assert "sentiment" not in data
    assert "risk" not in data
    assert "segmentation" not in data
    assert data["timeout"] is True


async def test_module_status_demand_false_when_payload_empty(
    auth_client: AsyncClient, db_session: AsyncSession
) -> None:
    """
    LLM 关闭/失败时段落库的空 demand 结构不算有数据（demand 信号 False）。
    """
    report_date = date(2026, 8, 3)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="d" * 64,
            scan_window_start=datetime(2026, 8, 3, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 4, tzinfo=timezone.utc),
            demand_analysis_json={"topics": [], "demands": [], "top_questions": []},
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/module-status",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["demand"] is False


def _minutes_payload() -> Dict[str, Any]:
    """构造完整纪要栏目 payload（一组一成员两条目：实施含点评、回访无点评）。"""
    return {
        "stats": {
            "impl_count": 1,
            "visit_count": 1,
            "member_count": 1,
            "zero_submission_members": [
                {"group_id": 1, "group_name": "实施一组", "staff_name": "李四", "wx_user_id": "wx_lisi"}
            ],
        },
        "groups": [
            {
                "group_id": 1,
                "group_name": "实施一组",
                "members": [
                    {
                        "staff_name": "孟然",
                        "wx_user_id": "wx_member",
                        "items": [
                            {
                                "type": "implementation",
                                "type_label": "实施纪要",
                                "source": "wecom_group",
                                "base_info": "客户名：太原嘉多悦\n实施时间：2026年10月27日 第一天",
                                "today_work": "项目启动会；系统初始化配置培训",
                                "issues": "周转物货款合并结算问题",
                                "tomorrow_plan": "录入正式业务基础数据",
                                "comment": {
                                    "msgid": "m1",
                                    "problem_solution": "筐子款与货款两套账分开管理",
                                    "today_work": "完成启动会与初始化培训",
                                    "boss_view": "老板关注减员增效",
                                    "anomaly": "",
                                    "tip": "跟进历史测试数据清理",
                                },
                                "room_name": "观麦实施服务群",
                                "msgtime": 1_780_000_000_000,
                                "staff_name": "孟然",
                                "dedup": True,
                            },
                            {
                                "type": "visit",
                                "type_label": "回访纪要",
                                "source": "wecom_group",
                                "base_info": "客户名：海南鸿骏食品有限公司",
                                "today_work": "称重入库复秤数据问题排查",
                                "issues": "",
                                "tomorrow_plan": "",
                                "comment": None,
                                "room_name": "观麦实施服务群",
                                "msgtime": 1_780_003_600_000,
                                "staff_name": "孟然",
                                "dedup": False,
                            },
                        ],
                    }
                ],
            }
        ],
    }


async def test_minutes_endpoint_and_module_status(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    /chat-analysis/minutes 返回按实施组分块的条目与五段点评；module-status 新增 minutes 信号。
    """
    report_date = date(2026, 11, 4)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="m" * 64,
            scan_window_start=datetime(2026, 11, 4, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 11, 5, tzinfo=timezone.utc),
            minutes_json=_minutes_payload(),
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/minutes",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["stats"]["impl_count"] == 1 and data["stats"]["visit_count"] == 1
    assert data["stats"]["zero_submission_members"][0]["staff_name"] == "李四"
    group = data["groups"][0]
    assert group["group_name"] == "实施一组"
    member = group["members"][0]
    assert member["staff_name"] == "孟然"
    impl_item = member["items"][0]
    assert impl_item["type"] == "implementation" and impl_item["type_label"] == "实施纪要"
    assert impl_item["comment"]["boss_view"] == "老板关注减员增效"
    assert impl_item["dedup"] is True
    assert member["items"][1]["comment"] is None  # 点评缺失降级为 None

    # module-status：minutes 非空 → True
    resp_status = await auth_client.post(
        "/chat-analysis/module-status",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp_status.status_code == 200
    assert resp_status.json()["data"]["minutes"] is True


async def test_minutes_endpoint_empty_and_missing(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    evening/night 槽不承载纪要（minutes_json 空 → module-status False、端点返回空结构）；报告不存在 404。
    """
    report_date = date(2026, 11, 3)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="evening",
            status="succeeded",
            source_fingerprint="n" * 64,
            scan_window_start=datetime(2026, 11, 3, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 11, 4, tzinfo=timezone.utc),
        )
    )
    await db_session.commit()

    resp_status = await auth_client.post(
        "/chat-analysis/module-status",
        json={"report_date": report_date.isoformat(), "time_slot": "evening"},
    )
    assert resp_status.status_code == 200
    assert resp_status.json()["data"]["minutes"] is False

    resp = await auth_client.post(
        "/chat-analysis/minutes",
        json={"report_date": report_date.isoformat(), "time_slot": "evening"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"] == {
        "stats": {"impl_count": 0, "visit_count": 0, "member_count": 0, "zero_submission_members": []},
        "groups": [],
    }

    resp_missing = await auth_client.post(
        "/chat-analysis/minutes",
        json={"report_date": "2026-11-02", "time_slot": "day"},
    )
    assert resp_missing.status_code == 404


async def test_requirements_endpoint(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    需求分析清单端点：返回分组结构与统计摘要；报告不存在返回业务错误。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    report_date = date(2026, 8, 4)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="g" * 64,
            scan_window_start=datetime(2026, 8, 4, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 5, tzinfo=timezone.utc),
            requirement_analysis_json={
                "groups": [
                    {
                        "group_name": "AI组",
                        "items": [
                            {
                                "issue_summary": "多个客户反馈订单导出缺少汇总行",
                                "requirement": "订单导出支持汇总行开关",
                                "priority": "P1",
                                "module": "订单",
                                "customers": [{"customer_name": "客户A", "room_name": "群A"}],
                                "evidence_message_ids": ["m1"],
                            }
                        ],
                    }
                ],
                "summary": {"group_count": 1, "item_count": 1, "p1_count": 1, "customer_count": 1},
            },
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/requirements",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["groups"][0]["group_name"] == "AI组"
    assert data["groups"][0]["items"][0]["priority"] == "P1"
    assert data["summary"]["p1_count"] == 1

    resp_missing = await auth_client.post(
        "/chat-analysis/requirements",
        json={"report_date": "2026-08-05", "time_slot": "day"},
    )
    assert resp_missing.status_code == 404
    assert resp_missing.json()["code"] == ErrorCode.NOT_FOUND


async def test_demand_endpoint_grouped_by_owner_department(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    诉求内容分析端点：按群负责人所属部门分组（未绑定置底）、分类中文标签与摘要正确。
    """
    report_date = date(2026, 8, 6)
    dept = Department(name="AI组-诉求测试")
    db_session.add(dept)
    await db_session.flush()
    staff = Staff(wx_user_id="wx-demand-1", name="负责人甲", department_id=dept.id, is_active=True)
    db_session.add(staff)
    await db_session.flush()
    db_session.add(Room(roomid="room-d-1", room_name="绑定群", owner_staff_id=staff.id, owner_wx_user_id="wx-demand-1"))
    db_session.add(Room(roomid="room-d-2", room_name="未绑定群"))
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="h" * 64,
            scan_window_start=datetime(2026, 8, 6, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 7, tzinfo=timezone.utc),
            demand_analysis_json={
                "topics": [
                    {"topic": "物流", "count": 2, "sample_question": "何时发货", "evidence_message_ids": ["m1"]}
                ],
                "demands": [
                    {
                        "category": "consultation",
                        "title": "绑定群的咨询",
                        "detail": "d1",
                        "customer_name": "客户A",
                        "roomid": "room-d-1",
                        "room_name": "绑定群",
                        "evidence_message_ids": ["m1"],
                    },
                    {
                        "category": "complaint",
                        "title": "未绑定群的投诉",
                        "detail": "d2",
                        "customer_name": "客户B",
                        "roomid": "room-d-2",
                        "room_name": "未绑定群",
                        "evidence_message_ids": ["m2"],
                    },
                ],
                "top_questions": [{"question": "何时到账", "count": 1, "evidence_message_ids": ["m3"]}],
            },
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/demand",
        json={"report_date": report_date.isoformat(), "time_slot": "day"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert [g["group_name"] for g in data["groups"]] == ["AI组-诉求测试", "未绑定"]
    assert data["groups"][0]["items"][0]["category_label"] == "咨询"
    assert data["groups"][0]["items"][0]["owner_group"] == "AI组-诉求测试"
    assert data["groups"][1]["items"][0]["title"] == "未绑定群的投诉"
    assert data["summary"]["group_count"] == 2
    assert data["summary"]["item_count"] == 2
    assert data["summary"]["unbound_count"] == 1
    assert data["summary"]["category_counts"] == {"咨询": 1, "投诉": 1}
    assert data["topics"][0]["topic"] == "物流"
    assert data["top_questions"][0]["question"] == "何时到账"


async def test_demand_endpoint_month_rejected(auth_client: AsyncClient) -> None:
    """月报模式请求诉求内容分析返回业务错误（400）。"""
    resp = await auth_client.post(
        "/chat-analysis/demand",
        json={"report_date": "2026-08-31", "time_slot": "month"},
    )
    assert resp.status_code == 400


async def test_demand_endpoint_missing_404(auth_client: AsyncClient) -> None:
    """报告不存在时返回 404。"""
    resp = await auth_client.post(
        "/chat-analysis/demand",
        json={"report_date": "2026-08-08", "time_slot": "day"},
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == ErrorCode.NOT_FOUND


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
    """统一导出端点（月报 timeout 栏目）：返回 xlsx base64，表头与日报一致、仅含 day 槽超时/未回复。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_month": "2026-08", "module": "timeout"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["filename"] == "chat_report_2026-08_月报_超时会话清单.xlsx"
    rows = list(load_workbook(BytesIO(base64.b64decode(payload["content_base64"]))).active.iter_rows(values_only=True))
    assert rows[0] == ("群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时")
    assert len(rows) == 3  # 表头 + 2 条 day 槽记录


async def test_monthly_timeout_export_month_missing_404(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """统一导出端点同样校验月报存在性。"""
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_month": "2026-06", "module": "timeout"},
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == ErrorCode.NOT_FOUND


async def test_monthly_export_rejects_llm_module(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """月报模式导出 LLM 栏目（requirement / demand）返回业务错误。"""
    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_month": "2026-08", "module": "requirement"},
    )
    assert resp.status_code == 400 or resp.status_code == 422
    assert resp.json()["code"] == ErrorCode.INVALID_REQUEST

    resp_demand = await auth_client.post(
        "/chat-analysis/export",
        json={"report_month": "2026-08", "module": "demand"},
    )
    assert resp_demand.status_code == 400 or resp_demand.status_code == 422
    assert resp_demand.json()["code"] == ErrorCode.INVALID_REQUEST


async def test_export_invalid_module(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """不存在的栏目标识返回业务错误。"""
    db_session.add(
        ChatAnalysisReport(
            report_date=date(2026, 8, 6),
            time_slot="day",
            status="succeeded",
            source_fingerprint="h" * 64,
            scan_window_start=datetime(2026, 8, 6, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 7, tzinfo=timezone.utc),
        )
    )
    await db_session.commit()
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": "2026-08-06", "time_slot": "day", "module": "nonexistent"},
    )
    assert resp.json()["code"] == ErrorCode.INVALID_REQUEST


async def test_export_all_multi_sheet(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """module=all 生成多 sheet 单工作簿（跳过空栏目）。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_month": "2026-08", "module": "all"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["filename"] == "chat_report_2026-08_月报_全量导出.xlsx"
    workbook = load_workbook(BytesIO(base64.b64decode(payload["content_base64"])))
    assert "超时会话清单" in workbook.sheetnames
    assert "需求分析清单" not in workbook.sheetnames  # 月报无 LLM 栏目


async def test_export_daily_requirement_with_filters(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """日报 requirement 导出：group/priority 筛选生效，表头含组与优先级列。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    report_date = date(2026, 8, 7)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="i" * 64,
            scan_window_start=datetime(2026, 8, 7, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 8, tzinfo=timezone.utc),
            requirement_analysis_json={
                "groups": [
                    {
                        "group_name": "AI组",
                        "items": [
                            {
                                "issue_summary": "问题A",
                                "requirement": "需求A",
                                "priority": "P1",
                                "module": "订单",
                                "customers": [],
                                "evidence_message_ids": ["m1"],
                            },
                            {
                                "issue_summary": "问题B",
                                "requirement": "需求B",
                                "priority": "P2",
                                "module": "采购",
                                "customers": [],
                                "evidence_message_ids": ["m2"],
                            },
                        ],
                    },
                    {
                        "group_name": "交付组",
                        "items": [
                            {
                                "issue_summary": "问题C",
                                "requirement": "需求C",
                                "priority": "P1",
                                "module": "分拣",
                                "customers": [],
                                "evidence_message_ids": ["m3"],
                            }
                        ],
                    },
                ],
                "summary": {"group_count": 2, "item_count": 3, "p1_count": 2, "customer_count": 0},
            },
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "module": "requirement", "group": "AI组"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    rows = list(load_workbook(BytesIO(base64.b64decode(payload["content_base64"]))).active.iter_rows(values_only=True))
    assert rows[0] == ("组", "客户问题汇总", "提炼需求", "优先级", "模块", "来源客户")
    assert len(rows) == 3  # 表头 + AI组 2 项（交付组被过滤）

    resp_p1 = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "module": "requirement", "priority": "P1"},
    )
    rows_p1 = list(
        load_workbook(BytesIO(base64.b64decode(resp_p1.json()["data"]["content_base64"]))).active.iter_rows(
            values_only=True
        )
    )
    assert len(rows_p1) == 3  # 表头 + 2 条 P1（跨组）


async def test_export_minutes_daily_rows_and_comment_column(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """日报 module=minutes：行与条目一致、五段点评合并为一列、all 全量导出含该 sheet。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    report_date = date(2026, 11, 4)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="k" * 64,
            scan_window_start=datetime(2026, 11, 4, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 11, 5, tzinfo=timezone.utc),
            minutes_json=_minutes_payload(),
        )
    )
    await db_session.commit()

    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "module": "minutes"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["filename"] == "chat_report_2026-11-04_白天_实施回访纪要.xlsx"
    rows = list(load_workbook(BytesIO(base64.b64decode(payload["content_base64"]))).active.iter_rows(values_only=True))
    assert rows[0] == (
        "组",
        "姓名",
        "纪要类型",
        "基本信息",
        "今日重点工作内容",
        "客户问题及方案",
        "明日计划",
        "五段点评",
        "原文摘要",
    )
    assert len(rows) == 3  # 表头 + 两条目
    impl_row, visit_row = rows[1], rows[2]
    assert impl_row[0] == "实施一组" and impl_row[1] == "孟然" and impl_row[2] == "实施纪要"
    assert "问题/方案：" in impl_row[7] and "老板视角：" in impl_row[7]  # 点评合并列
    assert visit_row[2] == "回访纪要" and visit_row[7] in ("", None)  # 无点评条目点评列为空

    # all 全量导出含纪要 sheet
    resp_all = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "module": "all"},
    )
    workbook_all = load_workbook(BytesIO(base64.b64decode(resp_all.json()["data"]["content_base64"])))
    assert "实施回访纪要" in workbook_all.sheetnames


async def test_export_minutes_monthly_empty_comment(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """月报 minutes 可导出（月报子集支持）且点评列为空（月报不生成点评）。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    cst = timezone(timedelta(hours=8))
    monthly_payload = _minutes_payload()
    for group in monthly_payload["groups"]:
        for member in group["members"]:
            for item in member["items"]:
                item["comment"] = None
    db_session.add(
        ChatAnalysisReport(
            report_date=date(2026, 11, 30),
            time_slot="month",
            status="succeeded",
            source_fingerprint="l" * 64,
            scan_window_start=datetime(2026, 11, 1, tzinfo=cst),
            scan_window_end=datetime(2026, 12, 1, tzinfo=cst),
            prompt_version="monthly",
            minutes_json=monthly_payload,
        )
    )
    await db_session.commit()

    resp = await auth_client.post("/chat-analysis/export", json={"report_month": "2026-11", "module": "minutes"})
    assert resp.status_code == 200
    rows = list(
        load_workbook(BytesIO(base64.b64decode(resp.json()["data"]["content_base64"]))).active.iter_rows(
            values_only=True
        )
    )
    assert len(rows) == 3  # 表头 + 两条目
    assert all(row[7] in ("", None) for row in rows[1:])  # 月报点评列为空


async def test_export_no_content_returns_business_error(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """报告存在但目标栏目无数据时返回业务错误（无可导出内容）。"""
    report_date = date(2026, 8, 8)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="j" * 64,
            scan_window_start=datetime(2026, 8, 8, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 9, tzinfo=timezone.utc),
        )
    )
    await db_session.commit()
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": report_date.isoformat(), "time_slot": "day", "module": "requirement"},
    )
    assert resp.json()["code"] == ErrorCode.INVALID_REQUEST


async def test_export_report_missing_404(auth_client: AsyncClient) -> None:
    """日报不存在时统一导出返回 404。"""
    resp = await auth_client.post(
        "/chat-analysis/export",
        json={"report_date": "2026-08-09", "time_slot": "day", "module": "timeout"},
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == ErrorCode.NOT_FOUND


async def test_monthly_timeout_conversations_filters(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """月报超时清单筛选：status=unanswered 仅未回复。"""
    await _seed_month_fixture(db_session)
    resp = await auth_client.post(
        "/chat-analysis/monthly-timeout-conversations",
        json={"report_month": "2026-08", "page": 1, "page_size": 20, "status": "unanswered"},
    )
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["total"] == 1
    assert payload["items"][0]["question_msgid"] == "q-day-unanswered"


async def test_daily_timeout_conversations_filters(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """日报超时清单服务端筛选：关键字/状态组合 + 总数正确。"""
    report_date = date(2026, 8, 10)
    db_session.add(
        ChatAnalysisReport(
            report_date=report_date,
            time_slot="day",
            status="succeeded",
            source_fingerprint="k" * 64,
            scan_window_start=datetime(2026, 8, 10, tzinfo=timezone.utc),
            scan_window_end=datetime(2026, 8, 11, tzinfo=timezone.utc),
            overview_json={"timeout_count": 2, "unanswered_count": 1},
        )
    )
    db_session.add_all(
        [
            ChatAnalysisReplyEvent(
                report_date=report_date,
                time_slot="day",
                roomid="room-x",
                room_name="厦门好壶气贸易群",
                customer_wx_user_id="cx1",
                customer_name="厦门好壶气贸易",
                question_msgid="q1",
                question_msgtime=1_754_400_000_000,
                question_content="订单无法导出怎么办",
                reply_msgid="r1",
                reply_duration_seconds=1200,
                staff_name="彭丽",
                is_timeout=True,
                bucket="over_30",
            ),
            ChatAnalysisReplyEvent(
                report_date=report_date,
                time_slot="day",
                roomid="room-y",
                room_name="测试群B",
                customer_wx_user_id="cx2",
                question_msgid="q2",
                question_msgtime=1_754_500_000_000,
                question_content="另一个问题",
                bucket="unanswered",
            ),
        ]
    )
    await db_session.commit()

    # 关键字命中客户名/群名/问题内容
    resp_kw = await auth_client.post(
        "/chat-analysis/timeout-conversations",
        json={
            "report_date": report_date.isoformat(),
            "time_slot": "day",
            "page": 1,
            "page_size": 20,
            "keyword": "好壶气",
        },
    )
    payload_kw = resp_kw.json()["data"]
    assert payload_kw["total"] == 1
    assert payload_kw["items"][0]["question_msgid"] == "q1"

    # 状态=未回复
    resp_un = await auth_client.post(
        "/chat-analysis/timeout-conversations",
        json={
            "report_date": report_date.isoformat(),
            "time_slot": "day",
            "page": 1,
            "page_size": 20,
            "status": "unanswered",
        },
    )
    assert resp_un.json()["data"]["total"] == 1
    assert resp_un.json()["data"]["items"][0]["question_msgid"] == "q2"

    # 回复人精确筛选
    resp_resp = await auth_client.post(
        "/chat-analysis/timeout-conversations",
        json={
            "report_date": report_date.isoformat(),
            "time_slot": "day",
            "page": 1,
            "page_size": 20,
            "responder": "彭丽",
        },
    )
    assert resp_resp.json()["data"]["total"] == 1

    # 无命中关键字
    resp_none = await auth_client.post(
        "/chat-analysis/timeout-conversations",
        json={
            "report_date": report_date.isoformat(),
            "time_slot": "day",
            "page": 1,
            "page_size": 20,
            "keyword": "不存在关键字",
        },
    )
    assert resp_none.json()["data"]["total"] == 0
