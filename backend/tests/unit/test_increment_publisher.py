#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_increment_publisher.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 增量事件发布器（(date,room) 分组与载荷 / maxlen 参数 / 异常吞掉 / 空批零调用 / close 幂等）

import json
from datetime import date
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

from scheduler.chat_sync.increment_publisher import IncrementPublisher
from utils.constants import CHAT_INCREMENTAL_STREAM, STREAM_MAXLEN


def _msg(roomid: str, msgid: str, room_name: str = "") -> Dict[str, Any]:
    """
    构造一条格式化消息。

    :param roomid: 群 ID
    :type roomid: str
    :param msgid: 消息 ID
    :type msgid: str
    :param room_name: 群名
    :type room_name: str
    :return: 消息字典
    :rtype: Dict[str, Any]
    """
    return {
        "msgid": msgid,
        "roomid": roomid,
        "room_name": room_name,
        "msgtype": "text",
        "content": "hi",
        "sender_type": 3,
        "msgtime": 1760000000000,
    }


def _patch_redis(fake_redis: AsyncMock):
    """
    将发布器的 Redis 连接替换为 fake。

    :param fake_redis: AsyncMock 的 Redis 客户端
    :type fake_redis: AsyncMock
    :return: patch 上下文管理器
    """
    return patch(
        "scheduler.chat_sync.increment_publisher.aioredis.from_url",
        return_value=fake_redis,
    )


class TestPublishBatch:
    """publish_batch — 分组粒度、载荷契约、xadd 参数"""

    async def test_publishes_one_event_per_date_room(self) -> None:
        """wr_a 跨两日 + wr_b 一日 → 3 个 (date, room) 键各一条事件，messages 仅含该群该批消息"""
        fake_redis = AsyncMock()
        publisher = IncrementPublisher()
        with _patch_redis(fake_redis):
            published = await publisher.publish_batch(
                {
                    date(2026, 10, 14): [
                        _msg("wr_a", "a1", "群A"),
                        _msg("wr_b", "b1", "群B"),
                        _msg("wr_a", "a2", "群A"),
                    ],
                    date(2026, 10, 15): [_msg("wr_a", "a3", "群A")],
                },
                last_seq=123,
            )

        assert published == 3
        assert fake_redis.xadd.await_count == 3
        events: List[Dict[str, Any]] = []
        for call in fake_redis.xadd.call_args_list:
            stream_name = call.args[0]
            fields = call.args[1]
            assert stream_name == CHAT_INCREMENTAL_STREAM
            assert call.kwargs == {"maxlen": STREAM_MAXLEN, "approximate": True}
            events.append(json.loads(fields["data"]))
        by_key = {(e["collect_date"], e["roomid"]): e for e in events}
        assert set(by_key) == {("2026-10-14", "wr_a"), ("2026-10-14", "wr_b"), ("2026-10-15", "wr_a")}
        assert [m["msgid"] for m in by_key[("2026-10-14", "wr_a")]["messages"]] == ["a1", "a2"]
        assert by_key[("2026-10-14", "wr_a")]["room_name"] == "群A"
        for event in events:
            assert event["last_seq"] == 123
            assert isinstance(event["published_at"], int)
            assert event["messages"], "事件不得携带空消息列表"

    async def test_empty_batch_publishes_nothing(self) -> None:
        """空批（无消息）不发布任何事件"""
        fake_redis = AsyncMock()
        publisher = IncrementPublisher()
        with _patch_redis(fake_redis):
            published = await publisher.publish_batch({}, last_seq=1)
            published += await publisher.publish_batch({date(2026, 10, 15): []}, last_seq=1)

        assert published == 0
        fake_redis.xadd.assert_not_awaited()

    async def test_message_without_roomid_skipped(self) -> None:
        """无 roomid 的消息不产生事件（正常流程已被 fetcher 过滤，防御性跳过）"""
        orphan = _msg("", "x1")
        fake_redis = AsyncMock()
        publisher = IncrementPublisher()
        with _patch_redis(fake_redis):
            published = await publisher.publish_batch({date(2026, 10, 15): [orphan]}, last_seq=5)

        assert published == 0
        fake_redis.xadd.assert_not_awaited()

    async def test_redis_failure_is_swallowed_and_continues(self) -> None:
        """单事件发布失败仅告警继续，不上抛、不影响其余事件"""
        fake_redis = AsyncMock()
        fake_redis.xadd = AsyncMock(side_effect=[ConnectionError("down"), "id-2"])
        publisher = IncrementPublisher()
        with _patch_redis(fake_redis):
            published = await publisher.publish_batch(
                {date(2026, 10, 15): [_msg("wr_a", "a1"), _msg("wr_b", "b1")]},
                last_seq=9,
            )

        assert published == 1
        assert fake_redis.xadd.await_count == 2

    async def test_close_is_idempotent_and_opens_once(self) -> None:
        """close 幂等；一轮内多次发布复用同一连接"""
        fake_redis = AsyncMock()
        publisher = IncrementPublisher()
        with _patch_redis(fake_redis):
            batch = {date(2026, 10, 15): [_msg("wr_a", "a1")]}
            await publisher.publish_batch(batch, last_seq=1)
            await publisher.publish_batch(batch, last_seq=2)
        await publisher.close()
        await publisher.close()
        fake_redis.aclose.assert_awaited_once()
