#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_group_daily_chat_summary_repository.py
# @Author: 测试
# @Date: 2026/7/30
# @Desc: 群日聊天运营摘要 Repository 单元测试 — 覆盖各查询与状态写入方法

from datetime import date, datetime, timedelta, timezone
from typing import Optional

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.collection_tracker import CollectionTracker
from app.models.group_daily_chat_summary import GroupDailyChatSummary
from app.repositories.group_daily_chat_summary import GroupDailyChatSummaryRepository


def _make_summary(
    collect_date: date,
    roomid: str,
    status: str = "succeeded",
    fingerprint: str = "fp",
    retry_count: int = 0,
    summary_json: Optional[dict] = None,
    updated_at: Optional[datetime] = None,
) -> GroupDailyChatSummary:
    """构造一条摘要记录。"""
    return GroupDailyChatSummary(
        collect_date=collect_date,
        roomid=roomid,
        room_name=f"群-{roomid}",
        source_message_count=10,
        source_fingerprint=fingerprint,
        summary_json=summary_json if summary_json is not None else {"overview": "ok"},
        status=status,
        retry_count=retry_count,
        prompt_version="v1",
        updated_at=updated_at,
    )


@pytest.mark.usefixtures("db_session")
class TestGetByDateAndRoom:
    """get_by_date_and_room — 按日期+群查询有效摘要"""

    async def test_returns_summary_when_exists(self, db_session: AsyncSession) -> None:
        """存在未删除摘要时返回实例"""
        target_date = date(2026, 7, 20)
        repo = GroupDailyChatSummaryRepository(db_session)
        db_session.add(_make_summary(target_date, "room_a"))
        await db_session.commit()

        result = await repo.get_by_date_and_room(target_date, "room_a")
        assert result is not None
        assert result.roomid == "room_a"

    async def test_returns_none_when_missing(self, db_session: AsyncSession) -> None:
        """不存在返回 None"""
        repo = GroupDailyChatSummaryRepository(db_session)
        result = await repo.get_by_date_and_room(date(2026, 7, 20), "absent")
        assert result is None

    async def test_ignores_deleted_record(self, db_session: AsyncSession) -> None:
        """已逻辑删除的记录不返回"""
        target_date = date(2026, 7, 20)
        summary = _make_summary(target_date, "room_a")
        summary.is_deleted = 1
        db_session.add(summary)
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        result = await repo.get_by_date_and_room(target_date, "room_a")
        assert result is None


class TestListSuccessDates:
    """list_success_dates — 含成功摘要的日期列表"""

    async def test_returns_distinct_dates_desc(self, db_session: AsyncSession) -> None:
        """返回去重后的日期，按倒序"""
        db_session.add(_make_summary(date(2026, 7, 20), "r1", status="succeeded"))
        db_session.add(_make_summary(date(2026, 7, 22), "r2", status="succeeded"))
        db_session.add(_make_summary(date(2026, 7, 22), "r3", status="succeeded"))
        db_session.add(_make_summary(date(2026, 7, 21), "r4", status="failed"))
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        dates = await repo.list_success_dates()
        assert dates == [date(2026, 7, 22), date(2026, 7, 20)]

    async def test_ignores_deleted(self, db_session: AsyncSession) -> None:
        """逻辑删除的成功摘要不计入"""
        summary = _make_summary(date(2026, 7, 20), "r1", status="succeeded")
        summary.is_deleted = 1
        db_session.add(summary)
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        assert await repo.list_success_dates() == []


class TestListSuccessByDate:
    """list_success_by_date — 分页查询当日成功摘要"""

    async def test_paginates_and_returns_total(self, db_session: AsyncSession) -> None:
        """分页正确且 total 反映当日成功摘要总数"""
        target_date = date(2026, 7, 20)
        for index in range(5):
            db_session.add(_make_summary(target_date, f"room_{index:02d}", status="succeeded"))
        db_session.add(_make_summary(target_date, "room_99", status="failed"))
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        records, total = await repo.list_success_by_date(target_date, page=1, page_size=2)
        assert total == 5
        assert len(records) == 2
        assert records[0].roomid == "room_00"

    async def test_filters_other_dates(self, db_session: AsyncSession) -> None:
        """只返回目标日期"""
        db_session.add(_make_summary(date(2026, 7, 20), "r1", status="succeeded"))
        db_session.add(_make_summary(date(2026, 7, 21), "r2", status="succeeded"))
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        records, total = await repo.list_success_by_date(date(2026, 7, 20), page=1, page_size=10)
        assert total == 1
        assert records[0].roomid == "r1"


class TestListCompletedRecords:
    """list_completed_records — 关联 CollectionTracker 取已完成采集的群日源记录"""

    async def test_returns_records_with_tracker_success(self, db_session: AsyncSession) -> None:
        """tracker 成功的日期返回对应群日记录"""
        target_date = date(2026, 7, 20)
        db_session.add(
            ChatRecordDay(
                collect_date=target_date,
                roomid="room_a",
                room_name="g",
                message_count=1,
                messages_json=[],
            )
        )
        db_session.add(CollectionTracker(collect_date=target_date, status="success", message_count=1))
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        records = await repo.list_completed_records([target_date])
        roomids = [record.roomid for record in records]
        assert "room_a" in roomids

    async def test_filters_when_tracker_missing(self, db_session: AsyncSession) -> None:
        """没有 tracker 成功的日期不返回"""
        target_date = date(2026, 7, 20)
        db_session.add(
            ChatRecordDay(
                collect_date=target_date,
                roomid="room_a",
                room_name="g",
                message_count=1,
                messages_json=[],
            )
        )
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        records = await repo.list_completed_records([target_date])
        assert records == []

    async def test_filters_by_roomid_when_provided(self, db_session: AsyncSession) -> None:
        """指定 roomid 时只返回该群"""
        target_date = date(2026, 7, 20)
        db_session.add(
            ChatRecordDay(
                collect_date=target_date,
                roomid="room_a",
                room_name="g",
                message_count=1,
                messages_json=[],
            )
        )
        db_session.add(
            ChatRecordDay(
                collect_date=target_date,
                roomid="room_b",
                room_name="g",
                message_count=1,
                messages_json=[],
            )
        )
        db_session.add(CollectionTracker(collect_date=target_date, status="success", message_count=2))
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        records = await repo.list_completed_records([target_date], roomid="room_a")
        assert len(records) == 1
        assert records[0].roomid == "room_a"


class TestReclaimStaleGenerating:
    """reclaim_stale_generating — 将长期 generating 标记为 stale"""

    async def test_marks_old_generating_as_stale(self, db_session: AsyncSession) -> None:
        """超时 generating 被标记 stale 并返回数量"""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
        old = _make_summary(date(2026, 7, 20), "room_old", status="generating")
        old.updated_at = cutoff - timedelta(hours=1)
        db_session.add(old)
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        reclaimed = await repo.reclaim_stale_generating(cutoff)
        assert reclaimed == 1
        refreshed = await repo.get_by_date_and_room(date(2026, 7, 20), "room_old")
        assert refreshed is not None
        assert refreshed.status == "stale"

    async def test_keeps_recent_generating(self, db_session: AsyncSession) -> None:
        """未超时 generating 不动"""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
        recent = _make_summary(date(2026, 7, 20), "room_recent", status="generating")
        recent.updated_at = datetime.now(timezone.utc)
        db_session.add(recent)
        await db_session.commit()

        repo = GroupDailyChatSummaryRepository(db_session)
        reclaimed = await repo.reclaim_stale_generating(cutoff)
        assert reclaimed == 0
