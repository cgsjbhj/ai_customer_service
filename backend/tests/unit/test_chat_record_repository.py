#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record_repository.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: 单测 — 全量查询/排序/跨日期隔离/upsert msgid 去重合并/mark_collected 增量累计/partial 视为缺失

from datetime import date, timedelta
from typing import Any, Dict, List

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.collection_tracker import CollectionTracker
from app.repositories.chat_record import ChatRecordRepository, CollectionTrackerRepository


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


def _msg(msgid: str, msgtime: int) -> Dict[str, Any]:
    """
    构造单条消息字典。

    :param msgid: 消息 ID
    :param msgtime: 消息时间戳（毫秒）
    :return: 消息字典
    :rtype: Dict[str, Any]
    """
    return {"msgid": msgid, "msgtime": msgtime, "msgtype": "text", "content": f"c-{msgid}"}


# ── upsert 合并 ──────────────────────────────────────


async def test_upsert_new_record_inserts_as_is(db_session: AsyncSession) -> None:
    """
    新群聊首次写入：新建行，messages_json 为该批全部消息，净增量 = 批大小。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = ChatRecordRepository(db_session)
    msgs = [_msg("m1", 1000), _msg("m2", 2000)]

    record, delta = await repo.upsert(date(2026, 8, 12), "wr_a", "群A", msgs)

    assert record.message_count == 2
    assert [m["msgid"] for m in record.messages_json] == ["m1", "m2"]
    assert delta == 2


async def test_upsert_merges_all_new_msgids(db_session: AsyncSession) -> None:
    """
    已有记录 + 全部新 msgid：合并为两端之和（凌晨段 + 白天段），净增量 = 新 msgid 数。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = ChatRecordRepository(db_session)
    await repo.upsert(date(2026, 8, 12), "wr_a", "群A", [_msg("m1", 100), _msg("m2", 200)])

    record, delta = await repo.upsert(date(2026, 8, 12), "wr_a", None, [_msg("m3", 300), _msg("m4", 400)])

    assert record.message_count == 4
    assert {m["msgid"] for m in record.messages_json} == {"m1", "m2", "m3", "m4"}
    assert [m["msgid"] for m in record.messages_json] == ["m1", "m2", "m3", "m4"]
    assert delta == 2  # 净增 2 条（m3, m4 全新）


async def test_upsert_dedupes_by_msgid_newer_wins(db_session: AsyncSession) -> None:
    """
    已有记录 + 部分重复 msgid：去重，后到内容覆盖先到，净增量 = 仅新 msgid 数（非批大小）。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = ChatRecordRepository(db_session)
    await repo.upsert(date(2026, 8, 12), "wr_a", "群A", [_msg("m1", 100), _msg("m2", 200)])

    # m1 重复但 content 不同（模拟后到覆盖）
    record, delta = await repo.upsert(date(2026, 8, 12), "wr_a", None, [_msg("m1", 100), _msg("m3", 300)])

    assert record.message_count == 3  # m1, m2, m3
    m1 = next(m for m in record.messages_json if m["msgid"] == "m1")
    assert m1["content"] == "c-m1"  # 后到版本
    assert delta == 1  # 净增仅 m3，m1 重叠不增计数


async def test_upsert_empty_messages_keeps_existing(db_session: AsyncSession) -> None:
    """
    空消息列表合并已有记录：保留已有，不误清空，净增 0。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = ChatRecordRepository(db_session)
    await repo.upsert(date(2026, 8, 12), "wr_a", "群A", [_msg("m1", 100), _msg("m2", 200)])

    record, delta = await repo.upsert(date(2026, 8, 12), "wr_a", None, [])

    assert record.message_count == 2
    assert {m["msgid"] for m in record.messages_json} == {"m1", "m2"}
    assert delta == 0


async def test_upsert_merges_out_of_order_by_msgtime(db_session: AsyncSession) -> None:
    """
    已有段时间靠后、新段时间靠前：合并后按 msgtime 升序，与写入顺序无关。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = ChatRecordRepository(db_session)
    # 已有：白天段（msgtime 大）
    await repo.upsert(date(2026, 8, 12), "wr_a", "群A", [_msg("day1", 5000), _msg("day2", 6000)])

    # 新：凌晨段（msgtime 小，本应在白天段之前）
    record, _ = await repo.upsert(date(2026, 8, 12), "wr_a", None, [_msg("dawn1", 100), _msg("dawn2", 200)])

    assert [m["msgid"] for m in record.messages_json] == ["dawn1", "dawn2", "day1", "day2"]


# ── mark_collected 增量累计 ───────────────────────────


async def test_mark_collected_creates_with_default_success(db_session: AsyncSession) -> None:
    """
    新建 tracker 默认 status=success，message_count 与 last_seq 直赋。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = CollectionTrackerRepository(db_session)

    await repo.mark_collected(date(2026, 8, 12), count=30, last_seq=1500)
    record = await repo.get_by_date(date(2026, 8, 12))

    assert record.status == CollectionTracker.STATUS_SUCCESS
    assert record.message_count == 30
    assert record.last_seq == 1500


async def test_mark_collected_accumulates_count_and_max_seq(db_session: AsyncSession) -> None:
    """
    已存在记录：message_count 累加、last_seq 取 max、status 更新为入参。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = CollectionTrackerRepository(db_session)
    await repo.mark_collected(date(2026, 8, 12), count=30, last_seq=1500, status=CollectionTracker.STATUS_PARTIAL)

    # 次日重采：count 累加、seq 取 max、status 翻转 success
    await repo.mark_collected(date(2026, 8, 12), count=80, last_seq=2000, status=CollectionTracker.STATUS_SUCCESS)
    record = await repo.get_by_date(date(2026, 8, 12))

    assert record.status == CollectionTracker.STATUS_SUCCESS
    assert record.message_count == 110  # 30 + 80
    assert record.last_seq == 2000  # max(1500, 2000)


async def test_mark_collected_seq_takes_max_when_new_lower(db_session: AsyncSession) -> None:
    """
    新批次 last_seq 比已有小（seq 回退场景）：取较大值不回退。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = CollectionTrackerRepository(db_session)
    await repo.mark_collected(date(2026, 8, 12), count=10, last_seq=3000)

    await repo.mark_collected(date(2026, 8, 12), count=5, last_seq=1000)
    record = await repo.get_by_date(date(2026, 8, 12))

    assert record.last_seq == 3000
    assert record.message_count == 15


# ── get_missing_dates 视 partial 为缺失 ───────────────


async def test_get_missing_dates_treats_partial_as_missing(db_session: AsyncSession) -> None:
    """
    补拉窗口内 partial 状态日期视为缺失，纳入补拉。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = CollectionTrackerRepository(db_session)
    today = date(2026, 8, 14)
    # 窗口 [today-5, today-2] = [8-9, 8-12]
    # 8-10 成功，8-11 partial，8-12 无记录
    await repo.mark_collected(date(2026, 8, 10), count=5, last_seq=100, status=CollectionTracker.STATUS_SUCCESS)
    await repo.mark_collected(date(2026, 8, 11), count=3, last_seq=200, status=CollectionTracker.STATUS_PARTIAL)

    missing = await repo.get_missing_dates(today)

    # 8-9 无记录、8-11 partial、8-12 无记录 → 缺失；8-10 success 不缺
    assert date(2026, 8, 9) in missing
    assert date(2026, 8, 11) in missing
    assert date(2026, 8, 12) in missing
    assert date(2026, 8, 10) not in missing


async def test_get_missing_dates_all_success_returns_empty(db_session: AsyncSession) -> None:
    """
    补拉窗口内全部 success 时返回空列表。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    repo = CollectionTrackerRepository(db_session)
    today = date(2026, 8, 14)
    # 窗口 [today-5, today-2] = [8-9, 8-12]，全部 success
    cursor = today - timedelta(days=5)
    while cursor <= today - timedelta(days=2):
        await repo.mark_collected(cursor, count=1, last_seq=1, status=CollectionTracker.STATUS_SUCCESS)
        cursor += timedelta(days=1)

    missing = await repo.get_missing_dates(today)

    assert missing == []
