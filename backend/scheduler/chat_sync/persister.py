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

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.chat_record import (
    ChatRecordRepository,
    CollectionTrackerRepository,
)
from app.services.chat_image_service import ChatImageMeta, register_file_record
from utils.logger_setup import logger


class ChatPersister:
    """
    消息持久化器

    职责：
    1. 将 fetcher 返回的按日期分组消息按 roomid 重新分组
    2. 按 (collect_date, roomid) 维度 upsert 到 chat_record_days 表
    3. 在全部写入完成后更新 collection_tracker 表
    """

    def __init__(self, session: AsyncSession) -> None:
        """
        :param session: SQLAlchemy 异步 Session
        """
        self._session = session
        self._chat_repo = ChatRecordRepository(session)
        self._tracker_repo = CollectionTrackerRepository(session)

    # ── 公开入口 ───────────────────────────────────────

    async def persist_by_date(
        self,
        messages_by_date: Dict[date, List[Dict[str, Any]]],
        last_seq: int,
        image_metas: Optional[Dict[str, ChatImageMeta]] = None,
    ) -> Dict[date, int]:
        """
        持久化 fetcher 采集到的消息

        按日期分组 → 按 roomid 重新分组 → upsert → 标记采集完成

        :param messages_by_date: fetcher 输出: date → [msg, ...]
        :type messages_by_date: Dict[date, List[Dict[str, Any]]]
        :param last_seq: 本次采集的最大 seq
        :type last_seq: int
        :param image_metas: msgid → ChatImageMeta，事务外已下载上传的图片元数据；为 None 或空则跳过 image 登记
        :type image_metas: Optional[Dict[str, ChatImageMeta]]
        :return: date → 该日写入的消息总数
        :rtype: Dict[date, int]
        """
        date_counts: Dict[date, int] = {}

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
                        registered = await register_file_record(self._session, meta, msg)
                        msg["file_record_id"] = registered["file_record_id"]
                        msg["image_url"] = registered["image_url"]

                await self._chat_repo.upsert(
                    collect_date=collect_date,
                    roomid=roomid,
                    room_name=room_name,
                    messages=room_msgs,
                )
                day_total += len(room_msgs)

            # 标记该日采集完成
            await self._tracker_repo.mark_collected(
                collect_date=collect_date,
                count=day_total,
                last_seq=last_seq,
            )

            date_counts[collect_date] = day_total
            logger.info(
                "持久化完成: date=%s, groups=%d, total_msgs=%d",
                collect_date,
                len(grouped_by_room),
                day_total,
            )

        await self._session.commit()
        return date_counts
