#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_record.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 群聊记录 Repository — 封装 ChatRecordDay 和 CollectionTracker 的数据访问
#        scheduler 独立进程使用 AsyncSessionLocal 直接建 session，不经过 get_db

from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.collection_tracker import CollectionTracker
from app.repositories.base import BaseRepository
from utils.logger_setup import logger


class ChatRecordRepository(BaseRepository[ChatRecordDay]):
    """
    群聊记录 Repository
    提供按天/群维度的 CRUD 操作

    :param db: SQLAlchemy 异步 Session
    """

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=ChatRecordDay, db=db)

    async def list_groups(
        self,
        collect_date: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[ChatRecordDay], int]:
        """
        获取群聊列表（分页），可选按日期过滤

        :param collect_date: 可选 ISO 日期字符串 (如 "2026-07-12")
        :type collect_date: Optional[str]
        :param page: 页码，从 1 开始
        :type page: int
        :param page_size: 每页条数
        :type page_size: int
        :return: (ChatRecordDay 行列表, 总数)
        :rtype: Tuple[List[ChatRecordDay], int]
        """
        # 构建公共 where 条件
        conditions = []
        if collect_date:
            target_date = date.fromisoformat(collect_date)
            conditions.append(ChatRecordDay.collect_date == target_date)

        # count 查询
        count_stmt = select(func.count()).select_from(ChatRecordDay)
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        count_result = await self.db.execute(count_stmt)
        total = count_result.scalar() or 0

        # 主查询（分页）
        stmt = select(ChatRecordDay)
        if conditions:
            stmt = stmt.where(*conditions)
        stmt = stmt.order_by(ChatRecordDay.collect_date.desc(), ChatRecordDay.roomid.asc())
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(stmt)
        return list(result.scalars().all()), total

    async def get_by_date_and_room(self, collect_date: str, roomid: str) -> Optional[ChatRecordDay]:
        """
        按日期和群 ID 查询单行

        :param collect_date: ISO 日期字符串
        :type collect_date: str
        :param roomid: 企微群聊 ID
        :type roomid: str
        :return: ChatRecordDay 实例，不存在返回 None
        :rtype: Optional[ChatRecordDay]
        """
        target_date = date.fromisoformat(collect_date)
        stmt = select(ChatRecordDay).where(
            ChatRecordDay.collect_date == target_date,
            ChatRecordDay.roomid == roomid,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all_by_date(self, collect_date: str) -> List[ChatRecordDay]:
        """
        按采集日期全量查询当日全部群日记录，按 roomid 升序。

        供导出使用：不过滤 CollectionTracker 状态（存在记录即有数据，导出可见），
        也不分页截断，保证当日全部群全部消息一次性取出。

        :param collect_date: ISO 日期字符串 (如 "2026-07-12")
        :type collect_date: str
        :return: 当日全部 ChatRecordDay 行列表，按 roomid 升序
        :rtype: List[ChatRecordDay]
        """
        target_date = date.fromisoformat(collect_date)
        stmt = (
            select(ChatRecordDay).where(ChatRecordDay.collect_date == target_date).order_by(ChatRecordDay.roomid.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def list_completed_by_date(self, collect_date: date) -> List[ChatRecordDay]:
        """
        查询某日采集成功（CollectionTracker.status=success）的全部群日记录，按 roomid 排序。

        :param collect_date: 采集日期
        :type collect_date: date
        :return: 群日记录列表
        :rtype: List[ChatRecordDay]
        """
        result = await self.db.execute(
            select(ChatRecordDay)
            .join(
                CollectionTracker,
                CollectionTracker.collect_date == ChatRecordDay.collect_date,
            )
            .where(
                ChatRecordDay.collect_date == collect_date,
                ChatRecordDay.is_deleted == 0,
                CollectionTracker.status == "success",
                CollectionTracker.is_deleted == 0,
            )
            .order_by(ChatRecordDay.roomid.asc())
        )
        return list(result.scalars().all())

    async def upsert(
        self,
        collect_date: date,
        roomid: str,
        room_name: Optional[str],
        messages: List[Dict[str, Any]],
    ) -> Tuple[ChatRecordDay, int]:
        """
        按 (collect_date, roomid) 维度 upsert

        若已存在该日该群记录，按 msgid 去重合并新消息到已有 messages_json（后到覆盖先到），
        按消息时间升序排序后整体回写，message_count 更新为合并后数量；
        若不存在，新增一行。

        同一日期同群被多次采集时（如启动当天采到凌晨段、次日采到白天段），
        多次 upsert SHALL 累加而非覆盖，保证最终 messages_json 包含完整一天。

        :param collect_date: 采集日期
        :type collect_date: date
        :param roomid: 企微群聊 ID
        :type roomid: str
        :param room_name: 群名称
        :type room_name: Optional[str]
        :param messages: 消息数组
        :type messages: List[Dict[str, Any]]
        :return: (更新后的 ChatRecordDay 实例, 本次净增消息数)
            净增 = 合并后总数 - 合并前总数（去重后的真实增量，新建时 = 批大小）
            用于 CollectionTracker.message_count 累加，避免传入原始批大小在 msgid 重叠时虚高
        :rtype: Tuple[ChatRecordDay, int]
        """
        existing = await self.get_by_date_and_room(collect_date.isoformat(), roomid)

        if existing:
            before_count = len(existing.messages_json or [])
            existing.messages_json = self._merge_messages(existing.messages_json or [], messages)
            existing.message_count = len(existing.messages_json)
            if room_name:
                existing.room_name = room_name
            await self.db.flush()
            return existing, existing.message_count - before_count

        record = ChatRecordDay(
            collect_date=collect_date,
            roomid=roomid,
            room_name=room_name,
            message_count=len(messages),
            messages_json=messages,
        )
        self.db.add(record)
        await self.db.flush()
        return record, len(messages)

    @staticmethod
    def _merge_messages(
        existing: List[Dict[str, Any]],
        incoming: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        按 msgid 去重合并两组消息，并按 msgtime 升序排序

        合并策略：以 msgid 为键（缺失 msgid 的消息视其 msgid 为空串，逐条保留不去重），
        先放已有消息，再用新消息覆盖同 msgid 项（后到优先）。合并后按 msgtime 升序排序，
        msgtime 相同时保留合并后的相对顺序（Python sort 稳定）。

        :param existing: 已落库的消息列表
        :type existing: List[Dict[str, Any]]
        :param incoming: 本次新采的消息列表
        :type incoming: List[Dict[str, Any]]
        :return: 合并去重 + 时间排序后的消息列表
        :rtype: List[Dict[str, Any]]
        """
        merged_by_msgid: Dict[str, Dict[str, Any]] = {}
        # msgid 缺失的消息无法按键去重，单独按出现顺序保留
        no_msgid: List[Dict[str, Any]] = []
        for msg in list(existing) + list(incoming):
            msgid = msg.get("msgid", "")
            if msgid:
                merged_by_msgid[msgid] = msg
            else:
                no_msgid.append(msg)
        merged = list(merged_by_msgid.values()) + no_msgid
        merged.sort(key=lambda m: m.get("msgtime", 0))
        return merged

    async def list_expired_before(self, threshold: date) -> List[ChatRecordDay]:
        """
        查询采集日期早于阈值的过期记录

        供 30 天过期清理任务扫描需要清理的群聊记录行。物理删任务使用原生查询,
        不需 ActiveQuery 过滤 is_deleted。

        :param threshold: 过期阈值日期, 早于该日期的记录视为过期 (不含阈值日)
        :type threshold: date
        :return: 过期记录列表
        :rtype: List[ChatRecordDay]
        """
        stmt = select(ChatRecordDay).where(ChatRecordDay.collect_date < threshold)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def physical_delete_by_id(self, record_id: int) -> None:
        """
        按主键物理删除 (DELETE 行, 破例不走逻辑删除)

        群聊记录过期整体清理, 参照 FileRecordRepository.physical_delete_by_id 的破例注释:
        过期数据不保留审计痕迹, 直接物理删行。

        :param record_id: ChatRecordDay 主键
        :type record_id: int
        :return: None
        :rtype: None
        """
        stmt = sa_delete(ChatRecordDay).where(ChatRecordDay.id == record_id)
        await self.db.execute(stmt)


class CollectionTrackerRepository(BaseRepository[CollectionTracker]):
    """
    采集进度 Repository

    :param db: SQLAlchemy 异步 Session
    """

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=CollectionTracker, db=db)

    async def get_last_seq(self) -> int:
        """
        获取所有已采集记录中的最大 seq，用于断点续拉
        首次运行时无记录，返回 0

        :return: 最大 seq 值
        :rtype: int
        """
        stmt = select(func.max(CollectionTracker.last_seq))
        result = await self.db.execute(stmt)
        max_seq = result.scalar()
        return max_seq if max_seq is not None else 0

    async def get_missing_dates(self, today: date) -> List[date]:
        """
        查询 (today-5) 到 (today-2) 之间尚未完整采集的日期

        判定标准为 status == success（完整采完）；partial（当天仅采到部分）
        及任何非 success 记录均视为缺失，纳入补拉目标。

        :param today: 今天的日期
        :type today: date
        :return: 缺失的日期列表
        :rtype: List[date]
        """
        start = today - timedelta(days=5)
        end = today - timedelta(days=2)

        stmt = select(CollectionTracker.collect_date).where(
            CollectionTracker.collect_date.between(start, end),
            CollectionTracker.status == CollectionTracker.STATUS_SUCCESS,
        )
        result = await self.db.execute(stmt)
        collected = {row[0] for row in result.all()}

        missing: List[date] = []
        cursor = start
        while cursor <= end:
            if cursor not in collected:
                missing.append(cursor)
            cursor += timedelta(days=1)

        return missing

    async def mark_collected(
        self,
        collect_date: date,
        count: int,
        last_seq: int,
        status: str = CollectionTracker.STATUS_SUCCESS,
    ) -> None:
        """
        标记某天的采集进度

        对已存在的 tracker 记录：message_count 累加本次 count、last_seq 取较大值、
        status 更新为入参。对新建记录：按入参赋值。累加语义支持同一日期被多次采集
        （启动当天采到凌晨段、次日采到白天段）时不丢失前次计数。

        :param collect_date: 已采集的日期
        :type collect_date: date
        :param count: 本次采集的消息数（已存在记录时累加）
        :type count: int
        :param last_seq: 本次采集的最大 seq（已存在记录时取较大值）
        :type last_seq: int
        :param status: 采集状态，success（完整）或 partial（当天部分），默认 success
        :type status: str
        :return: None
        :rtype: None
        """
        existing = await self.get_by_date(collect_date)

        if existing:
            existing.status = status
            existing.message_count = existing.message_count + count
            existing.last_seq = max(existing.last_seq, last_seq)
        else:
            tracker = CollectionTracker(
                collect_date=collect_date,
                status=status,
                message_count=count,
                last_seq=last_seq,
            )
            self.db.add(tracker)

        await self.db.flush()

    async def get_by_date(self, collect_date: date) -> Optional[CollectionTracker]:
        """
        按日期查询采集记录

        :param collect_date: 日期
        :type collect_date: date
        :return: CollectionTracker 实例，不存在返回 None
        :rtype: Optional[CollectionTracker]
        """
        stmt = select(CollectionTracker).where(CollectionTracker.collect_date == collect_date)
        result = await self.db.execute(stmt)
        record = result.scalar_one_or_none()
        logger.debug(f"get_by_date: collect_date={collect_date}, exists={record is not None}")
        return record

    async def get_seq_before_date(self, before_date: date) -> int:
        """
        查询 before_date 之前最近的成功采集记录的 last_seq，用于回填空缺日期时的起始 seq。

        若 before_date 之前无任何成功采集记录，返回 0（从头拉取）。

        :param before_date: 目标日期（不含该日）
        :type before_date: date
        :return: 最近的成功采集记录的 last_seq；无记录返回 0
        :rtype: int
        """
        stmt = select(func.max(CollectionTracker.last_seq)).where(
            CollectionTracker.collect_date < before_date,
            CollectionTracker.status == "success",
            CollectionTracker.is_deleted == 0,
        )
        result = await self.db.execute(stmt)
        max_seq = result.scalar()
        return max_seq if max_seq is not None else 0
