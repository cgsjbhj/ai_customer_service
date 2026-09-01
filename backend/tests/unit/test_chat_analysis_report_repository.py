#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_repository.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告仓储测试 — 时长口径 overview / 超时过滤 / 事件拉取

from datetime import date
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_analysis_report import ChatAnalysisReplyEvent
from app.models.department import Department
from app.models.staff import Staff
from app.repositories.chat_analysis_report import ChatAnalysisReportRepository


async def _add_event(
    db_session: AsyncSession,
    report_date: date,
    question_msgid: str,
    *,
    bucket: str = "under_1",
    responder_type: Optional[int] = None,
    staff: Optional[Staff] = None,
    responder_wx_user_id: Optional[str] = None,
    roomid: str = "room-1",
    reply_msgid: Optional[str] = None,
    reply_duration_seconds: Optional[int] = None,
    is_timeout: Optional[bool] = None,
    responsibility_mode: Optional[str] = None,
    assigned_staff_id: Optional[int] = None,
    time_slot: str = "day",
) -> None:
    """
    添加一条时效事件。

    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :param report_date: 报告日期
    :type report_date: date
    :param question_msgid: 问题消息 ID
    :type question_msgid: str
    :param bucket: 遗留分桶（默认 under_1）
    :type bucket: str
    :param responder_type: 回复人类型
    :type responder_type: Optional[int]
    :param staff: 已匹配员工
    :type staff: Optional[Staff]
    :param responder_wx_user_id: 未匹配人工回复人企微 ID
    :type responder_wx_user_id: Optional[str]
    :param roomid: 群 ID
    :type roomid: str
    :param reply_msgid: 回复消息 ID（None 表示未回复）
    :type reply_msgid: Optional[str]
    :param reply_duration_seconds: 回复等待时长（秒）
    :type reply_duration_seconds: Optional[int]
    :param is_timeout: 是否超时
    :type is_timeout: Optional[bool]
    :param responsibility_mode: 负责模式快照
    :type responsibility_mode: Optional[str]
    :param assigned_staff_id: 指派负责人
    :type assigned_staff_id: Optional[int]
    :param time_slot: 时段（day/evening/night）
    :type time_slot: str
    :return: None
    :rtype: None
    """
    db_session.add(
        ChatAnalysisReplyEvent(
            report_date=report_date,
            time_slot=time_slot,
            roomid=roomid,
            customer_wx_user_id=f"customer-{question_msgid}",
            question_msgid=question_msgid,
            question_msgtime=1_700_000_000_000,
            responder_type=responder_type,
            staff_id=staff.id if staff else None,
            staff_name=staff.name if staff else None,
            responder_wx_user_id=responder_wx_user_id,
            department_id=staff.department_id if staff else None,
            bucket=bucket,
            reply_msgid=reply_msgid,
            reply_duration_seconds=reply_duration_seconds,
            is_timeout=is_timeout,
            responsibility_mode=responsibility_mode,
            assigned_staff_id=assigned_staff_id,
        )
    )


async def test_aggregate_overview_duration(db_session: AsyncSession) -> None:
    """overview 纯时长口径 KPI + 回复时长分桶分布（buckets 按事件 bucket 列 group-by 计数）。"""
    report_date = date(2026, 8, 1)
    department = Department(name="客服部", code="service")
    db_session.add(department)
    await db_session.flush()
    staff = Staff(wx_user_id="staff-1", name="张三", department_id=department.id)
    db_session.add(staff)
    await db_session.flush()

    await _add_event(
        db_session,
        report_date,
        "q1",
        bucket="1_5",
        responder_type=2,
        staff=staff,
        reply_msgid="m1",
        reply_duration_seconds=60,
        is_timeout=False,
        responsibility_mode="exclusive",
    )
    await _add_event(
        db_session,
        report_date,
        "q2",
        bucket="5_15",
        responder_type=2,
        staff=staff,
        reply_msgid="m2",
        reply_duration_seconds=1000,
        is_timeout=True,
        responsibility_mode="exclusive",
    )
    await _add_event(db_session, report_date, "q3", bucket="unanswered")  # reply_msgid 默认 None → 未回复
    await _add_event(
        db_session,
        report_date,
        "q4",
        responder_type=1,
        reply_msgid="m4",
        reply_duration_seconds=30,
        is_timeout=False,
    )
    await db_session.flush()

    ov = await ChatAnalysisReportRepository(db_session).aggregate_overview(report_date, "day")

    assert ov["total_turns"] == 4
    assert ov["answered_count"] == 3
    assert ov["avg_reply_seconds"] == 363.3  # (60+1000+30)/3
    assert ov["timeout_count"] == 1
    assert ov["timeout_rate"] == round(1 / 3, 4)
    assert ov["unanswered_count"] == 1
    assert ov["customer_count"] == 4
    assert ov["staff_count"] == 1
    # 分桶分布：q1=1_5、q2=5_15、q3=unanswered、q4 默认 under_1，其余分桶补 0
    assert ov["buckets"] == {
        "under_1": 1,
        "1_5": 1,
        "5_15": 1,
        "15_30": 0,
        "over_30": 0,
        "unanswered": 1,
    }


async def test_list_timeout_conversations_filters_by_is_timeout_or_unanswered(
    db_session: AsyncSession,
) -> None:
    """超时清单只返回 is_timeout=True 或未回复；按时长倒序、未回复置后。"""
    report_date = date(2026, 8, 2)
    await _add_event(
        db_session,
        report_date,
        "t1",
        reply_msgid="m1",
        reply_duration_seconds=60,
        is_timeout=False,
        responsibility_mode="exclusive",
    )
    await _add_event(
        db_session,
        report_date,
        "t2",
        reply_msgid="m2",
        reply_duration_seconds=1000,
        is_timeout=True,
        responsibility_mode="exclusive",
    )
    await _add_event(db_session, report_date, "t3", bucket="unanswered")
    await db_session.flush()

    events, total = await ChatAnalysisReportRepository(db_session).list_timeout_conversations(report_date, "day", 1, 20)

    assert total == 2
    assert [e.question_msgid for e in events] == [
        "t2",
        "t3",
    ]  # t2 超时(1000s) 在前，t3 未回复置后


async def test_list_slot_events_returns_all(db_session: AsyncSession) -> None:
    """list_slot_events 返回该时段全部事件（供归责策略）。"""
    report_date = date(2026, 8, 3)
    await _add_event(db_session, report_date, "s1", responsibility_mode="exclusive")
    await _add_event(db_session, report_date, "s2", responsibility_mode="shared")
    await db_session.flush()

    events = await ChatAnalysisReportRepository(db_session).list_slot_events(report_date, "day")
    assert len(events) == 2
    assert {e.responsibility_mode for e in events} == {"exclusive", "shared"}


async def test_clear_by_date_keeps_month_report(db_session: AsyncSession) -> None:
    """clear_by_date 排除 month 槽：日报清空重生成不误删同日（月末）月报。"""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.models.chat_analysis_report import ChatAnalysisReport

    cst = timezone(timedelta(hours=8))
    report_date = date(2026, 8, 31)
    day_start = datetime(2026, 8, 31, 9, 0, tzinfo=cst)
    day_end = datetime(2026, 8, 31, 18, 30, tzinfo=cst)
    db_session.add_all(
        [
            ChatAnalysisReport(
                report_date=report_date,
                time_slot="day",
                status="succeeded",
                source_fingerprint="f-day",
                scan_window_start=day_start,
                scan_window_end=day_end,
                prompt_version="v1",
            ),
            ChatAnalysisReport(
                report_date=report_date,
                time_slot="evening",
                status="succeeded",
                source_fingerprint="f-evening",
                scan_window_start=day_end,
                scan_window_end=datetime(2026, 9, 1, 0, 0, tzinfo=cst),
                prompt_version="v1",
            ),
            ChatAnalysisReport(
                report_date=report_date,
                time_slot="month",
                status="succeeded",
                source_fingerprint="f-month",
                scan_window_start=datetime(2026, 8, 1, 0, 0, tzinfo=cst),
                scan_window_end=datetime(2026, 9, 1, 0, 0, tzinfo=cst),
                prompt_version="monthly",
            ),
        ]
    )
    await db_session.flush()

    removed = await ChatAnalysisReportRepository(db_session).clear_by_date(report_date)
    await db_session.flush()

    assert removed == 2  # 仅日报两槽被删
    remaining = (
        (await db_session.execute(select(ChatAnalysisReport).where(ChatAnalysisReport.report_date == report_date)))
        .scalars()
        .all()
    )
    assert [r.time_slot for r in remaining] == ["month"]


async def test_delete_month_report_targets_month_slot_only(db_session: AsyncSession) -> None:
    """delete_month_report 仅删除 month 槽行（月报幂等重建用）。"""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.models.chat_analysis_report import ChatAnalysisReport

    cst = timezone(timedelta(hours=8))
    report_date = date(2026, 8, 31)
    db_session.add_all(
        [
            ChatAnalysisReport(
                report_date=report_date,
                time_slot="day",
                status="succeeded",
                source_fingerprint="f-day",
                scan_window_start=datetime(2026, 8, 31, 9, 0, tzinfo=cst),
                scan_window_end=datetime(2026, 8, 31, 18, 30, tzinfo=cst),
                prompt_version="v1",
            ),
            ChatAnalysisReport(
                report_date=report_date,
                time_slot="month",
                status="failed",
                source_fingerprint="f-month",
                scan_window_start=datetime(2026, 8, 1, 0, 0, tzinfo=cst),
                scan_window_end=datetime(2026, 9, 1, 0, 0, tzinfo=cst),
                prompt_version="monthly",
            ),
        ]
    )
    await db_session.flush()

    removed = await ChatAnalysisReportRepository(db_session).delete_month_report(report_date)
    await db_session.flush()

    assert removed == 1
    remaining = (
        (await db_session.execute(select(ChatAnalysisReport).where(ChatAnalysisReport.report_date == report_date)))
        .scalars()
        .all()
    )
    assert [r.time_slot for r in remaining] == ["day"]


async def test_list_success_date_slots_excludes_month(db_session: AsyncSession) -> None:
    """dates 列表排除 month 槽：月报行不得进入报告页日期/时段下拉（防 8/31 仅月报日期时段为空）。"""
    from datetime import datetime, timedelta, timezone

    from app.models.chat_analysis_report import ChatAnalysisReport

    cst = timezone(timedelta(hours=8))

    def _mk(d: date, slot: str) -> ChatAnalysisReport:
        return ChatAnalysisReport(
            report_date=d,
            time_slot=slot,
            status="succeeded",
            source_fingerprint=f"f-{slot}",
            scan_window_start=datetime(d.year, d.month, d.day, tzinfo=cst),
            scan_window_end=datetime(d.year, d.month, d.day, 18, 30, tzinfo=cst),
            prompt_version="v1",
        )

    db_session.add_all([_mk(date(2026, 8, 30), "day"), _mk(date(2026, 8, 31), "month")])
    await db_session.flush()

    pairs = await ChatAnalysisReportRepository(db_session).list_success_date_slots()
    assert (date(2026, 8, 31), "month") not in pairs
    assert (date(2026, 8, 30), "day") in pairs


# ─ 区间超时清单（月报口径：仅 day 槽）────────────────────────────


async def test_list_timeout_conversations_range_day_slot_and_pagination(db_session: AsyncSession) -> None:
    """
    区间清单：仅命中指定槽集合（day）的超时/未回复事件，跨日聚合，分页与总数口径一致。
    """
    d1, d2 = date(2026, 8, 1), date(2026, 8, 2)
    await _add_event(db_session, d1, "q-timeout-1", reply_msgid="r1", reply_duration_seconds=960, is_timeout=True)
    await _add_event(db_session, d1, "q-unanswered-1")  # 未回复
    await _add_event(db_session, d1, "q-normal-1", reply_msgid="r2", reply_duration_seconds=30, is_timeout=False)
    await _add_event(db_session, d2, "q-timeout-2", reply_msgid="r3", reply_duration_seconds=1200, is_timeout=True)
    # evening 槽超时事件：不纳入 day 清单
    await _add_event(
        db_session,
        d1,
        "q-evening-timeout",
        reply_msgid="r4",
        reply_duration_seconds=999,
        is_timeout=True,
        time_slot="evening",
    )
    await db_session.flush()

    repo = ChatAnalysisReportRepository(db_session)
    events, total = await repo.list_timeout_conversations_range(d1, d2, ("day",), 1, 2)

    assert total == 3
    assert [e.question_msgid for e in events] == ["q-timeout-2", "q-timeout-1"]  # 等待时长降序
    page2, total2 = await repo.list_timeout_conversations_range(d1, d2, ("day",), 2, 2)
    assert total2 == 3
    assert [e.question_msgid for e in page2] == ["q-unanswered-1"]  # 未回复排最后


async def test_list_all_timeout_conversations_range_full_and_unanswered_last(db_session: AsyncSession) -> None:
    """全量区间清单：跨日全部命中，未回复（无时长）排在已回复之后。"""
    d1, d3 = date(2026, 8, 1), date(2026, 8, 3)
    await _add_event(db_session, d1, "q-short", reply_msgid="r1", reply_duration_seconds=60, is_timeout=True)
    await _add_event(db_session, d3, "q-long", reply_msgid="r2", reply_duration_seconds=1800, is_timeout=True)
    await _add_event(db_session, d2_ := date(2026, 8, 2), "q-none")  # noqa: F841 - 未回复
    await db_session.flush()

    events = await ChatAnalysisReportRepository(db_session).list_all_timeout_conversations_range(d1, d3, ("day",))

    assert [e.question_msgid for e in events] == ["q-long", "q-short", "q-none"]
