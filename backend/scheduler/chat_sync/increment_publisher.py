#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: increment_publisher.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 聊天增量消息事件发布器 — 采集批次持久化成功后, 按 (collect_date, roomid) 粒度
#        发布到 Redis Stream(FASTSTREAM db), 供消费者组订阅(at-least-once)。
#        发布失败仅记日志、绝不向上抛: 消息以 chat_record_days 为唯一存储, 事件仅服务准实时处理。

import json
import time
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import redis.asyncio as aioredis
from redis.asyncio import Redis as AIORedis

from app.core.config import settings
from utils.constants import CHAT_INCREMENTAL_STREAM, STREAM_MAXLEN
from utils.logger_setup import logger


class IncrementPublisher:
    """
    聊天增量消息事件发布器。

    持有任务级 AIORedis 连接（构造惰性、close 幂等），一轮采集任务内复用；
    ``publish_batch`` 将本批消息按 (collect_date, roomid) 重组逐群发布，
    单事件异常仅告警继续，返回成功发布的事件数。
    """

    def __init__(self, redis_url: Optional[str] = None) -> None:
        """
        :param redis_url: Redis 连接 URL，默认取 settings.FASTSTREAM_REDIS_URL（消费者订阅同一库）
        :type redis_url: Optional[str]
        """
        self._redis_url = redis_url or settings.FASTSTREAM_REDIS_URL
        self._redis: Optional[AIORedis] = None

    async def _ensure_redis(self) -> AIORedis:
        """
        惰性创建任务级 AIORedis 连接。

        :return: Redis 异步客户端
        :rtype: AIORedis
        """
        if self._redis is None:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
        return self._redis

    async def publish_batch(
        self,
        messages_by_date: Dict[date, List[Dict[str, Any]]],
        last_seq: int,
    ) -> int:
        """
        发布一批增量消息事件。

        按 (collect_date, roomid) 重组：每个「日期 + 群」一条事件，载荷含
        collect_date/roomid/room_name/messages/last_seq/published_at；
        空批不发布；携带近似 MAXLEN 修剪上限（遵循 redis-stream-lifecycle 契约）。

        :param messages_by_date: fetcher 输出: date → [msg, ...]
        :type messages_by_date: Dict[date, List[Dict[str, Any]]]
        :param last_seq: 本批采集游标（发布时的最大 seq）
        :type last_seq: int
        :return: 成功发布的事件数（0 = 无消息或全部失败）
        :rtype: int
        """
        events = self._build_events(messages_by_date, last_seq)
        if not events:
            return 0

        published = 0
        for event in events:
            try:
                redis_client = await self._ensure_redis()
                await redis_client.xadd(
                    CHAT_INCREMENTAL_STREAM,
                    {"data": json.dumps(event, ensure_ascii=False)},
                    maxlen=STREAM_MAXLEN,
                    approximate=True,
                )
                published += 1
            except Exception:
                logger.warning(
                    f"增量事件发布失败（不影响采集）: roomid={event.get('roomid')}, "
                    f"collect_date={event.get('collect_date')}, last_seq={last_seq}"
                )
        if published:
            logger.info(f"增量事件发布完成: {published}/{len(events)} 条")
        return published

    @staticmethod
    def _build_events(
        messages_by_date: Dict[date, List[Dict[str, Any]]],
        last_seq: int,
    ) -> List[Dict[str, Any]]:
        """
        将按日期分组的消息重组为 (collect_date, roomid) 粒度的事件列表。

        :param messages_by_date: fetcher 输出: date → [msg, ...]
        :type messages_by_date: Dict[date, List[Dict[str, Any]]]
        :param last_seq: 本批采集游标
        :type last_seq: int
        :return: 事件列表（无 roomid 的消息跳过，正常流程已被 fetcher 过滤）
        :rtype: List[Dict[str, Any]]
        """
        grouped: Dict[Tuple[date, str], Dict[str, Any]] = {}
        room_names: Dict[Tuple[date, str], str] = defaultdict(str)
        for collect_date, messages in messages_by_date.items():
            for msg in messages:
                roomid = msg.get("roomid", "")
                if not roomid:
                    continue
                key = (collect_date, roomid)
                grouped.setdefault(key, []).append(msg)
                if not room_names[key]:
                    room_names[key] = msg.get("room_name") or ""

        return [
            {
                "collect_date": collect_date.isoformat(),
                "roomid": roomid,
                "room_name": room_names[(collect_date, roomid)],
                "messages": messages,
                "last_seq": last_seq,
                "published_at": int(time.time()),
            }
            for (collect_date, roomid), messages in grouped.items()
        ]

    async def close(self) -> None:
        """
        关闭任务级连接（任务收尾调用，幂等）。

        :return: None
        :rtype: None
        """
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None
