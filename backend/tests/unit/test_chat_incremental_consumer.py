#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_incremental_consumer.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 聊天增量事件占位消费者（合法载荷 SUCCESS / 损坏载荷 DROP / 重复投递幂等）

import json
from typing import Any, Dict, List, Tuple

from consumer.base_consumer import ConsumerResult
from consumer.chat_incremental_consumer import ChatIncrementalConsumer


def _event_bytes(event: Dict[str, Any]) -> bytes:
    """
    构造事件原始字节。

    :param event: 事件字典
    :type event: Dict[str, Any]
    :return: JSON 编码字节
    :rtype: bytes
    """
    return json.dumps(event, ensure_ascii=False).encode("utf-8")


def _valid_event() -> Dict[str, Any]:
    """
    构造一条合法事件。

    :return: 事件字典
    :rtype: Dict[str, Any]
    """
    return {
        "collect_date": "2026-10-15",
        "roomid": "wr_1",
        "room_name": "客户群A",
        "messages": [{"msgid": "m1", "sender_type": 3, "msgtime": 1760000000000}],
        "last_seq": 123,
        "published_at": 1760000300,
    }


class TestUnpack:
    """unpack_message — 事件契约校验"""

    def test_valid_event_parsed(self) -> None:
        """合法事件解包为原字典"""
        event = _valid_event()
        assert ChatIncrementalConsumer().unpack_message(_event_bytes(event)) == event

    def test_non_object_rejected(self) -> None:
        """非 JSON 对象（数组/字符串）按永久失败拒绝"""
        consumer = ChatIncrementalConsumer()
        for raw in (b"[1,2]", b'"text"'):
            try:
                consumer.unpack_message(raw)
                raise AssertionError("应抛 ValueError")
            except ValueError:
                pass

    def test_missing_or_invalid_fields_rejected(self) -> None:
        """必填字段缺失或类型不符按永久失败拒绝"""
        consumer = ChatIncrementalConsumer()
        invalid_events = [
            {"roomid": "wr_1", "messages": [], "last_seq": 1},  # 缺 collect_date
            {"collect_date": "2026-10-15", "messages": [], "last_seq": 1},  # 缺 roomid
            {"collect_date": "2026-10-15", "roomid": "wr_1", "last_seq": 1},  # 缺 messages
            {"collect_date": "2026-10-15", "roomid": "wr_1", "messages": []},  # 缺 last_seq
            {"collect_date": "2026-10-15", "roomid": "wr_1", "messages": {}, "last_seq": 1},  # messages 非列表
            {"collect_date": "2026-10-15", "roomid": "wr_1", "messages": [], "last_seq": "x"},  # last_seq 非整数
            {"collect_date": "2026-10-15", "roomid": "wr_1", "messages": [], "last_seq": True},  # last_seq 是 bool
            {"collect_date": "2026-10-15", "roomid": "wr_1", "messages": [], "last_seq": -1},  # last_seq 负数
        ]
        for event in invalid_events:
            try:
                consumer.unpack_message(_event_bytes(event))
                raise AssertionError(f"应抛 ValueError: {event}")
            except ValueError:
                pass


class _FakeProcessor:
    """处理器替身：计数调用, 隔离真实 Redis/DB（真链路由 lua 行为测试与处理器测试覆盖）。"""

    def __init__(self) -> None:
        self.calls: int = 0
        self.events: List[Dict[str, Any]] = []

    async def process_event(self, event: Dict[str, Any]) -> Dict[str, int]:
        self.calls += 1
        self.events.append(event)
        return {"total": len(event["messages"]), "customer": 0, "valid_reply": 0, "ignored_staff": 0, "skipped": 0}


def _consumer_with_fake() -> Tuple[ChatIncrementalConsumer, _FakeProcessor]:
    """
    构造注入假处理器的消费者。

    :return: (消费者, 假处理器)
    :rtype: Tuple[ChatIncrementalConsumer, _FakeProcessor]
    """
    consumer = ChatIncrementalConsumer()
    fake = _FakeProcessor()
    consumer._build_processor = lambda db: fake  # noqa: E731  测试注入点
    return consumer, fake


class TestConsume:
    """consume — 实装消费行为（处理器注入替身）"""

    async def test_valid_event_consumes_success(self) -> None:
        """合法事件消费结果 SUCCESS 且驱动处理器一次"""
        consumer, fake = _consumer_with_fake()
        result = await consumer.consume(_event_bytes(_valid_event()))

        assert result is ConsumerResult.SUCCESS
        assert fake.calls == 1
        assert fake.events[0]["roomid"] == "wr_1"

    async def test_corrupt_payload_drops(self) -> None:
        """载荷 JSON 损坏按永久失败丢弃（DROP, 不触处理器）"""
        consumer, fake = _consumer_with_fake()
        result = await consumer.consume(b"\xff\xfe not json")

        assert result is ConsumerResult.DROP
        assert fake.calls == 0

    async def test_duplicate_delivery_is_idempotent(self) -> None:
        """同一事件重复投递两次均 SUCCESS 且各驱动处理器一次（幂等由状态机 Lua 吸收）"""
        consumer, fake = _consumer_with_fake()
        raw = _event_bytes(_valid_event())

        assert await consumer.consume(raw) is ConsumerResult.SUCCESS
        assert await consumer.consume(raw) is ConsumerResult.SUCCESS
        assert fake.calls == 2
