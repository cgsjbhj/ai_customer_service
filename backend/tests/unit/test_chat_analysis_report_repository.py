#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_repository.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析员工时效覆盖聚合测试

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
    bucket: str,
    responder_type: Optional[int] = None,
    staff: Optional[Staff] = None,
    responder_wx_user_id: Optional[str] = None,
) -> None:
    """
    添加一条时效事件。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :param report_date: 报告日期
    :type report_date: date
    :param question_msgid: 问题消息 ID
    :type question_msgid: str
    :param bucket: 时效分桶
    :type bucket: str
    :param responder_type: 回复人类型
    :type responder_type: Optional[int]
    :param staff: 已匹配员工
    :type staff: Optional[Staff]
    :param responder_wx_user_id: 未匹配人工回复人企微 ID
    :type responder_wx_user_id: Optional[str]
    :return: None
    :rtype: None
    """
    db_session.add(
        ChatAnalysisReplyEvent(
            report_date=report_date,
            time_slot="day",
            roomid="room-1",
            customer_wx_user_id=f"customer-{question_msgid}",
            question_msgid=question_msgid,
            question_msgtime=1_700_000_000_000,
            responder_type=responder_type,
            staff_id=staff.id if staff else None,
            staff_name=staff.name if staff else None,
            responder_wx_user_id=responder_wx_user_id,
            department_id=staff.department_id if staff else None,
            bucket=bucket,
        )
    )


async def test_aggregate_staff_timeliness_reconciles_every_event(
    db_session: AsyncSession,
) -> None:
    """
    已归属、无部门、未匹配人工、机器人及未回复事件均应进入覆盖摘要。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    report_date = date(2026, 8, 1)
    department = Department(name="客服部", code="service")
    db_session.add(department)
    await db_session.flush()
    assigned_staff = Staff(wx_user_id="staff-1", name="张三", department_id=department.id)
    unassigned_staff = Staff(wx_user_id="staff-2", name="李四", department_id=None)
    db_session.add_all([assigned_staff, unassigned_staff])
    await db_session.flush()

    await _add_event(db_session, report_date, "q-assigned", "under_1", 2, assigned_staff)
    await _add_event(db_session, report_date, "q-unassigned", "5_15", 2, unassigned_staff)
    await _add_event(
        db_session,
        report_date,
        "q-unmatched",
        "1_5",
        2,
        responder_wx_user_id="former-staff",
    )
    await _add_event(db_session, report_date, "q-bot", "under_1", 1)
    await _add_event(db_session, report_date, "q-unanswered", "unanswered")
    await db_session.flush()

    result = await ChatAnalysisReportRepository(db_session).aggregate_staff_timeliness(report_date, "day")

    assert result["coverage"] == {
        "total_event_count": 5,
        "assigned_staff_event_count": 2,
        "unmatched_staff_event_count": 1,
        "bot_event_count": 1,
        "unanswered_event_count": 1,
    }
    assert (
        result["coverage"]["assigned_staff_event_count"]
        + result["coverage"]["unmatched_staff_event_count"]
        + result["coverage"]["bot_event_count"]
        + result["coverage"]["unanswered_event_count"]
        == result["coverage"]["total_event_count"]
    )
    assert result["staffs"] == [
        {
            "staff_id": assigned_staff.id,
            "staff_name": "张三",
            "department_id": department.id,
            "buckets": {
                "under_1": 1,
                "1_5": 0,
                "5_15": 0,
                "15_30": 0,
                "over_30": 0,
                "unanswered": 0,
            },
        },
        {
            "staff_id": unassigned_staff.id,
            "staff_name": "李四",
            "department_id": None,
            "buckets": {
                "under_1": 0,
                "1_5": 0,
                "5_15": 1,
                "15_30": 0,
                "over_30": 0,
                "unanswered": 0,
            },
        },
    ]
    assert result["unmatched_responders"] == [
        {
            "staff_id": None,
            "staff_name": None,
            "responder_wx_user_id": "former-staff",
            "buckets": {
                "under_1": 0,
                "1_5": 1,
                "5_15": 0,
                "15_30": 0,
                "over_30": 0,
                "unanswered": 0,
            },
        }
    ]
