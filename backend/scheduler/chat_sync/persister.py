#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: persister.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 持久化层：将 fetcher 采集到的按日期分组消息写入数据库
#        负责按 roomid 重新分组 → ChatRecordDay upsert → CollectionTracker 标记

from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.collection_tracker import CollectionTracker
from app.repositories.chat_record import (
    ChatRecordRepository,
    CollectionTrackerRepository,
)
from app.services.chat_image_service import ChatImageMeta, register_file_record
from utils.logger_setup import logger
from utils.time_utils import today_cst


class ChatPersister:
    """
    消息持久化器

    职责：
    1. 将 fetcher 返回的按日期分组消息按 roomid 重新分组
    2. 按 (collect_date, roomid) 维度 upsert 到 chat_record_days 表
    3. 在全部写入完成后更新 collection_tracker 表
    """

    def __init__(self, session_factory: "async_sessionmaker[AsyncSession]") -> None:
        """
        :param session_factory: 异步 session 工厂（持久化时按需开短 session）
        """
        self._session_factory = session_factory

    # ── 公开入口 ───────────────────────────────────────

    async def persist_by_date(
        self,
        messages_by_date: Dict[date, List[Dict[str, Any]]],
        last_seq: int,
        image_metas: Optional[Dict[str, ChatImageMeta]] = None,
        today: Optional[date] = None,
    ) -> Dict[date, int]:
        """
        持久化 fetcher 采集到的消息

        按日期分组 → 按 roomid 重新分组 → upsert → 标记采集进度。
        当天（collect_date == today）标记 partial（仅采到凌晨段），非当天标记 success。

        :param messages_by_date: fetcher 输出: date → [msg, ...]
        :type messages_by_date: Dict[date, List[Dict[str, Any]]]
        :param last_seq: 本次采集的最大 seq
        :type last_seq: int
        :param image_metas: msgid → ChatImageMeta，事务外已下载上传的图片元数据；为 None 或空则跳过 image 登记
        :type image_metas: Optional[Dict[str, ChatImageMeta]]
        :param today: 启动当天日期，用于判定 collect_date 是否为当天（标 partial）；None 时取 date.today()
        :type today: Optional[date]
        :return: date → 该日写入的消息总数
        :rtype: Dict[date, int]
        """
        if today is None:
            today = today_cst()
        date_counts: Dict[date, int] = {}

        # 按需开短 session：消息 upsert + tracker 标记 + image 登记统一为一个事务提交，
        # 避免持有 idle 连接被对端回收（用时借、不用即还）。
        async with self._session_factory() as s:
            chat_repo = ChatRecordRepository(s)
            tracker_repo = CollectionTrackerRepository(s)

            for collect_date, messages in messages_by_date.items():
                if not messages:
                    continue

                # 按 roomid 重新分组
                grouped_by_room: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
                for msg in messages:
                    roomid = msg.get("roomid", "")
                    if roomid:
                        grouped_by_room[roomid].append(msg)

                # 逐 roomid upsert
                day_total = 0
                for roomid, room_msgs in grouped_by_room.items():
                    room_name: Any = room_msgs[0].get("room_name")

                    # 事务内: 对 image 消息登记/复用 file_record + 回填字段（与 upsert 同事务，commit 由本方法末尾统一）
                    if image_metas:
                        for msg in room_msgs:
                            if msg.get("msgtype") != "image":
                                continue
                            meta = image_metas.get(msg.get("msgid", ""))
                            if meta is None:
                                continue
                            registered = await register_file_record(s, meta, msg)
                            msg["file_record_id"] = registered["file_record_id"]
                            msg["image_url"] = registered["image_url"]

                    _, delta = await chat_repo.upsert(
                        collect_date=collect_date,
                        roomid=roomid,
                        room_name=room_name,
                        messages=room_msgs,
                    )
                    # 累加净增量（去重后），而非原始批大小，避免 msgid 重叠时 tracker 计数虚高
                    day_total += delta

                # 标记采集进度：当天 partial（仅采到部分），其余 success（完整）
                status = CollectionTracker.STATUS_PARTIAL if collect_date == today else CollectionTracker.STATUS_SUCCESS
                await tracker_repo.mark_collected(
                    collect_date=collect_date,
                    count=day_total,
                    last_seq=last_seq,
                    status=status,
                )

                date_counts[collect_date] = day_total
                logger.info(
                    f"持久化完成: date={collect_date}, status={status}, "
                    f"groups={len(grouped_by_room)}, total_msgs={day_total}"
                )

            await s.commit()
        return date_counts
