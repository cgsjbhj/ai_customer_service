#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_detail_cache.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 群详情 Redis 跨轮缓存 — get_group_detail 结果(dict/False)按 roomid 缓存, TTL 可配
#        高频增量采集下群详情缓存不能只存活于单次任务实例(每轮对全部活跃群重复调 API),
#        统一入应用 Redis(db0), dict 与 False(非客户群/已解散/跨企业/异常)均缓存。

import json
from typing import Any, Dict, Optional, Union

from app.core.config import settings
from app.core.redis import get_redis_client
from utils.logger_setup import logger

# 失败结果(False)哨兵: Redis 字符串值无法原生表达 False
_FALSE_SENTINEL = "__false__"

# 缓存键前缀
KEY_PREFIX = "chat_sync:room_detail:"


class RoomDetailCache:
    """
    群详情跨轮缓存（应用 Redis db0）。

    值编码：群详情 dict → JSON 字符串；False → 哨兵 ``__false__``。
    读写异常均不向上抛（读视为未命中、写仅告警），缓存故障不阻断采集主流程。
    """

    def __init__(self, db: int = 0) -> None:
        """
        :param db: Redis 数据库编号（默认 0，业务缓存）
        :type db: int
        """
        self._db = db

    async def get(self, roomid: str) -> Optional[Union[Dict[str, Any], bool]]:
        """
        读缓存。

        :param roomid: 企微群聊 ID
        :type roomid: str
        :return: 群详情 dict 或 False（哨兵还原）；未命中/异常/值损坏返回 None
        :rtype: Optional[Union[Dict[str, Any], bool]]
        """
        try:
            client = await get_redis_client(self._db)
            raw: Optional[str] = await client.get(KEY_PREFIX + roomid)
        except Exception:
            logger.warning(f"群详情缓存读取失败，视为未命中: roomid={roomid}")
            return None
        if raw is None:
            return None
        if raw == _FALSE_SENTINEL:
            return False
        try:
            decoded = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning(f"群详情缓存值损坏，视为未命中: roomid={roomid}")
            return None
        return decoded if isinstance(decoded, dict) else None

    async def set(self, roomid: str, detail: Union[Dict[str, Any], bool]) -> None:
        """
        写缓存（TTL 取 ``CHAT_SYNC_ROOM_DETAIL_TTL_SECONDS``）。

        :param roomid: 企微群聊 ID
        :type roomid: str
        :param detail: 群详情 dict 或 False（失败结果）
        :type detail: Union[Dict[str, Any], bool]
        :return: None
        :rtype: None
        """
        value = _FALSE_SENTINEL if detail is False else json.dumps(detail, ensure_ascii=False)
        try:
            client = await get_redis_client(self._db)
            await client.set(KEY_PREFIX + roomid, value, ex=settings.CHAT_SYNC_ROOM_DETAIL_TTL_SECONDS)
        except Exception:
            logger.warning(f"群详情缓存写入失败（不影响采集）: roomid={roomid}")
