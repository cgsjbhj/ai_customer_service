#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record_repository.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: ChatRecordRepository.list_all_by_date 单测 — 全量查询、roomid 排序、跨日期隔离

from datetime import date
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.repositories.chat_record import ChatRecordRepository


async def _add_day(
    db_session: AsyncSession,
    collect_date: date,
    roomid: str,
    message_count: int = 1,
) -> ChatRecordDay:
    """
    插入一个群日记录行。

    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :param collect_date: 采集日期
    :type collect_date: date
    :param roomid: 企微群聊 ID
    :type roomid: str
    :param message_count: 消息数
    :type message_count: int
    :return: 已插入的 ChatRecordDay 实例
    :rtype: ChatRecordDay
    """
    record = ChatRecordDay(
        collect_date=collect_date,
        roomid=roomid,
        room_name=f"群-{roomid}",
        message_count=message_count,
        messages_json=[{"msgid": f"{roomid}-{i}", "msgtype": "text", "content": "hi"} for i in range(message_count)],
    )
    db_session.add(record)
    await db_session.flush()
    return record


async def test_list_all_by_date_orders_by_roomid_asc(db_session: AsyncSession) -> None:
    """
    同一采集日期多群按 roomid 升序返回，不按插入顺序。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    target = date(2026, 8, 5)
    await _add_day(db_session, target, "wr_c")
    await _add_day(db_session, target, "wr_a")
    await _add_day(db_session, target, "wr_b")
    await db_session.flush()

    rows: List[ChatRecordDay] = await ChatRecordRepository(db_session).list_all_by_date(target.isoformat())

    assert [row.roomid for row in rows] == ["wr_a", "wr_b", "wr_c"]


async def test_list_all_by_date_empty_result(db_session: AsyncSession) -> None:
    """
    指定采集日期无任何记录时返回空列表。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    await _add_day(db_session, date(2026, 8, 5), "wr_x")
    await db_session.flush()

    rows = await ChatRecordRepository(db_session).list_all_by_date("2026-01-01")

    assert rows == []


async def test_list_all_by_date_different_dates_isolated(
    db_session: AsyncSession,
) -> None:
    """
    不同采集日期的记录互不串：查 8 月 1 日只返回 8 月 1 日的行。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    await _add_day(db_session, date(2026, 8, 1), "wr_1")
    await _add_day(db_session, date(2026, 8, 1), "wr_2")
    await _add_day(db_session, date(2026, 8, 2), "wr_3")
    await db_session.flush()

    rows = await ChatRecordRepository(db_session).list_all_by_date("2026-08-01")

    assert {row.roomid for row in rows} == {"wr_1", "wr_2"}
