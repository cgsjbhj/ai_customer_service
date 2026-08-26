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
    :return: None
    :rtype: None
    """
    db_session.add(
        ChatAnalysisReplyEvent(
            report_date=report_date,
            time_slot="day",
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
