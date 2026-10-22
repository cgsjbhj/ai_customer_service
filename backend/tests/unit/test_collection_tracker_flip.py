#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_collection_tracker_flip.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 采集进度翻尾 flip_past_dates_to_success（历史 partial 翻转 / 当天不动 / 已 success 不变）

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.collection_tracker import CollectionTracker
from app.repositories.chat_record import CollectionTrackerRepository


async def _add_tracker(
    db_session: AsyncSession,
    collect_date: date,
    status: str,
    message_count: int = 1,
    last_seq: int = 100,
) -> CollectionTracker:
    """
    插入一条采集进度记录。

    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :param collect_date: 采集日期
    :type collect_date: date
    :param status: 采集状态 (partial / success)
    :type status: str
    :param message_count: 消息数
    :type message_count: int
    :param last_seq: 游标
    :type last_seq: int
    :return: 已插入的 CollectionTracker 实例
    :rtype: CollectionTracker
    """
    tracker = CollectionTracker(
        collect_date=collect_date,
        status=status,
        message_count=message_count,
        last_seq=last_seq,
    )
    db_session.add(tracker)
    await db_session.flush()
    return tracker


async def _get_status(db_session: AsyncSession, collect_date: date) -> str:
    """
    查询指定日期的采集状态。

    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :param collect_date: 采集日期
    :type collect_date: date
    :return: 状态字符串
    :rtype: str
    """
    tracker = await CollectionTrackerRepository(db_session).get_by_date(collect_date)
    assert tracker is not None
    return tracker.status


async def test_flips_past_partial_only(db_session: AsyncSession) -> None:
    """
    历史日期 partial 翻转为 success；当天 partial 与历史 success 不受影响。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    today = date(2026, 10, 15)
    await _add_tracker(db_session, date(2026, 10, 13), CollectionTracker.STATUS_PARTIAL)
    await _add_tracker(db_session, date(2026, 10, 14), CollectionTracker.STATUS_SUCCESS)
    await _add_tracker(db_session, today, CollectionTracker.STATUS_PARTIAL)
    await db_session.flush()

    flipped = await CollectionTrackerRepository(db_session).flip_past_dates_to_success(today)

    assert flipped == 1
    assert await _get_status(db_session, date(2026, 10, 13)) == CollectionTracker.STATUS_SUCCESS
    assert await _get_status(db_session, date(2026, 10, 14)) == CollectionTracker.STATUS_SUCCESS
    assert await _get_status(db_session, today) == CollectionTracker.STATUS_PARTIAL


async def test_flip_returns_zero_when_nothing_to_flip(db_session: AsyncSession) -> None:
    """
    无历史 partial 记录时返回 0，不抛异常。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    today = date(2026, 10, 15)
    await _add_tracker(db_session, today, CollectionTracker.STATUS_PARTIAL)
    await db_session.flush()

    flipped = await CollectionTrackerRepository(db_session).flip_past_dates_to_success(today)

    assert flipped == 0
    assert await _get_status(db_session, today) == CollectionTracker.STATUS_PARTIAL


async def test_flip_does_not_touch_message_count_or_last_seq(db_session: AsyncSession) -> None:
    """
    翻尾仅改 status，不动 message_count / last_seq（游标与计数是采集事务的职责）。
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    today = date(2026, 10, 15)
    await _add_tracker(
        db_session,
        date(2026, 10, 13),
        CollectionTracker.STATUS_PARTIAL,
        message_count=30,
        last_seq=1500,
    )
    await db_session.flush()

    await CollectionTrackerRepository(db_session).flip_past_dates_to_success(today)

    tracker = await CollectionTrackerRepository(db_session).get_by_date(date(2026, 10, 13))
    assert tracker is not None
    assert tracker.status == CollectionTracker.STATUS_SUCCESS
    assert tracker.message_count == 30
    assert tracker.last_seq == 1500
