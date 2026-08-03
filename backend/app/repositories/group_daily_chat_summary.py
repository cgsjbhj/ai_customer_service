#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要 Repository

from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.collection_tracker import CollectionTracker
from app.models.group_daily_chat_summary import GroupDailyChatSummary
from app.repositories.base import BaseRepository


class GroupDailyChatSummaryRepository(BaseRepository[GroupDailyChatSummary]):
    """封装群日摘要的逻辑删除查询和状态写入。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=GroupDailyChatSummary, db=db)

    async def get_by_date_and_room(self, collect_date: date, roomid: str) -> Optional[GroupDailyChatSummary]:
        """
        按日期和群 ID 获取有效摘要。
        :param collect_date: 采集日期
        :type collect_date: date
        :param roomid: 群 ID
        :type roomid: str
        :return: 摘要或 None
        :rtype: Optional[GroupDailyChatSummary]
        """
        result = await self.db.execute(
            select(GroupDailyChatSummary).where(
                GroupDailyChatSummary.collect_date == collect_date,
                GroupDailyChatSummary.roomid == roomid,
                GroupDailyChatSummary.is_deleted == 0,
            )
        )
        return result.scalar_one_or_none()

    async def list_success_dates(self) -> List[date]:
        """查询含成功摘要的日期，按倒序返回。"""
        result = await self.db.execute(
            select(GroupDailyChatSummary.collect_date)
            .where(
                GroupDailyChatSummary.is_deleted == 0,
                GroupDailyChatSummary.status == "succeeded",
            )
            .distinct()
            .order_by(GroupDailyChatSummary.collect_date.desc())
        )
        return [row[0] for row in result.all()]

    async def list_success_by_date(
        self, collect_date: date, page: int, page_size: int
    ) -> Tuple[List[GroupDailyChatSummary], int]:
        """分页查询指定日期的成功摘要。"""
        conditions = (
            GroupDailyChatSummary.collect_date == collect_date,
            GroupDailyChatSummary.status == "succeeded",
            GroupDailyChatSummary.is_deleted == 0,
        )
        total = (
            await self.db.execute(select(func.count()).select_from(GroupDailyChatSummary).where(*conditions))
        ).scalar() or 0
        result = await self.db.execute(
            select(GroupDailyChatSummary)
            .where(*conditions)
            .order_by(GroupDailyChatSummary.roomid.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), total

    async def list_completed_records(
        self, collect_dates: List[date], roomid: Optional[str] = None
    ) -> List[ChatRecordDay]:
        """查询采集完成日期的有效源群日记录。"""
        conditions = [
            ChatRecordDay.collect_date.in_(collect_dates),
            ChatRecordDay.is_deleted == 0,
            CollectionTracker.status == "success",
            CollectionTracker.is_deleted == 0,
        ]
        if roomid:
            conditions.append(ChatRecordDay.roomid == roomid)
        result = await self.db.execute(
            select(ChatRecordDay)
            .join(
                CollectionTracker,
                CollectionTracker.collect_date == ChatRecordDay.collect_date,
            )
            .where(*conditions)
            .order_by(ChatRecordDay.collect_date.asc(), ChatRecordDay.roomid.asc())
        )
        return list(result.scalars().all())

    async def reclaim_stale_generating(self, before: datetime) -> int:
        """将长期生成中的记录标记为过期，供后续正常领取。"""
        result = await self.db.execute(
            select(GroupDailyChatSummary).where(
                GroupDailyChatSummary.status == "generating",
                GroupDailyChatSummary.updated_at < before,
                GroupDailyChatSummary.is_deleted == 0,
            )
        )
        records = list(result.scalars().all())
        for record in records:
            record.status = "stale"
        await self.db.flush()
        return len(records)
