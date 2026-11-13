#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_reply_timeout_lua.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: reply_timeout_turn/scan.lua 行为级测试 (真实 Redis 执行脚本本体, Redis 不可达自动 skip)
import uuid
from typing import Tuple

import pytest

import app.core.redis as redis_module
from app.core.redis import RedisClient, get_redis_client
from app.services.reply_timeout_state import (
    DONE_TTL_SECONDS,
    TURN_TTL_SECONDS,
    ReplyTimeoutState,
    ReplyTimeoutStateV2,
    get_open_turn_roomids,
    read_turn,
)

ROOM_TTL_MARGIN = 5


@pytest.fixture(autouse=True)
def _cleanup_redis_instances() -> None:
    """用例前后清理 RedisClient 单例注册表（连接池绑定事件循环, 轮换后复用旧池会报错）。"""
    RedisClient._instances.clear()
    redis_module._instances.clear()
    yield
    RedisClient._instances.clear()
    redis_module._instances.clear()


async def _probe_redis() -> bool:
    """探测 Redis 是否可达, 不可达时本文件全部跳过。"""
    try:
        client = await get_redis_client()
        conn = await client.get_conn()
        await conn.ping()
        return True
    except Exception:
        return False


@pytest.fixture
async def turn_env() -> Tuple[str, str]:
    """真实 Redis + 每用例独立 roomid（免残留）, 用后清理回合/索引/墓碑三键。"""
    if not await _probe_redis():
        pytest.skip("Redis 不可用, 跳过 Lua 行为级测试")
    client = await get_redis_client()
    conn = await client.get_conn()
    roomid = f"R:rt-lua-{uuid.uuid4().hex[:8]}"
    yield roomid, f"msgid-{roomid}"
    await conn.delete(f"rt:turn:{roomid}", f"rt:done:{roomid}")
    await conn.zrem("rt:open", roomid)


class TestTurnStateMachine:
    """reply_timeout_turn.lua：开启/归入/闭合/墓碑/TTL。"""

    async def test_customer_opens_new_turn(self, turn_env: Tuple[str, str]) -> None:
        """首条客户消息: 开启回合, 字段齐备, reminded=0, 索引就位, TTL 就位。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()

        opened = await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")

        assert opened is True
        turn = await read_turn(roomid)
        assert turn == {
            "turn_id": msgid,
            "first_at": "1700000000000",
            "excerpt": "何时发货？",
            "room_name": "测试群A",
            "reminded": "0",
            "exc_ph": "0",
        }
        assert roomid in await get_open_turn_roomids()
        client = await get_redis_client()
        conn = await client.get_conn()
        ttl = await conn.ttl(f"rt:turn:{roomid}")
        assert TURN_TTL_SECONDS - ROOM_TTL_MARGIN <= ttl <= TURN_TTL_SECONDS

    async def test_second_customer_message_joins_not_reopens(self, turn_env: Tuple[str, str]) -> None:
        """回合内后续客户消息: 归入当前回合, 首条时间/turn_id 不刷新。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")

        joined = await state.on_customer_message(roomid, f"{msgid}-later", 1700000060000, "还在吗", "测试群A")

        assert joined is False
        turn = await read_turn(roomid)
        assert turn is not None and turn["turn_id"] == msgid
        assert turn["first_at"] == "1700000000000"

    async def test_valid_reply_closes_turn(self, turn_env: Tuple[str, str]) -> None:
        """有效回复: 原子闭合（删回合 + 摘索引 + 写墓碑）。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")

        closed = await state.on_valid_reply(roomid)

        assert closed is True
        assert await read_turn(roomid) is None
        assert roomid not in await get_open_turn_roomids()
        client = await get_redis_client()
        conn = await client.get_conn()
        assert await conn.get(f"rt:done:{roomid}") == msgid
        done_ttl = await conn.ttl(f"rt:done:{roomid}")
        assert 0 < done_ttl <= DONE_TTL_SECONDS

    async def test_closed_turn_not_reopened_by_redelivery(self, turn_env: Tuple[str, str]) -> None:
        """同一事件重投（同首条 msgid）: 墓碑命中不重开。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")
        await state.on_valid_reply(roomid)

        reopened = await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")

        assert reopened is False
        assert await read_turn(roomid) is None
        assert roomid not in await get_open_turn_roomids()

    async def test_new_message_after_close_opens_fresh_turn(self, turn_env: Tuple[str, str]) -> None:
        """闭合后新首条消息（不同 msgid）: 开启新回合。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A")
        await state.on_valid_reply(roomid)

        opened = await state.on_customer_message(roomid, f"{msgid}-new", 1700000120000, "新问题", "测试群A")

        assert opened is True
        turn = await read_turn(roomid)
        assert turn is not None and turn["turn_id"] == f"{msgid}-new"

    async def test_close_without_open_is_noop(self, turn_env: Tuple[str, str]) -> None:
        """无开放回合时闭合: 幂等返回 False。"""
        roomid, _msgid = turn_env
        closed = await ReplyTimeoutState().on_valid_reply(roomid)
        assert closed is False

    async def test_excerpt_separator_sanitized(self, turn_env: Tuple[str, str]) -> None:
        """摘要含分隔符/换行: 打包协议字段不被破坏。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()

        await state.on_customer_message(roomid, msgid, 1700000000000, "多行\x1f注入\n尝试", "群\x1f名")

        turn = await read_turn(roomid)
        assert turn is not None
        assert "\x1f" not in turn["excerpt"] and "\n" not in turn["excerpt"]
        assert "\x1f" not in turn["room_name"]


class TestExcerptBackfill:
    """摘要补位（spec: timeout-message-context）：占位开回合 → 回合内首条文本单向补位。"""

    async def test_placeholder_turn_backfilled_by_text(self, turn_env: Tuple[str, str]) -> None:
        """图片开回合（占位摘要）→ 后续文本消息归入并补位摘要, first_at/turn_id 不变。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()

        opened = await state.on_customer_message(
            roomid, msgid, 1700000000000, "【图片】", "测试群A", is_placeholder=True
        )
        joined = await state.on_customer_message(
            roomid, f"{msgid}-text", 1700000060000, "订单不显示更新变动商品", "测试群A", is_placeholder=False
        )

        assert opened is True and joined is False
        turn = await read_turn(roomid)
        assert turn is not None
        assert turn["excerpt"] == "订单不显示更新变动商品"
        assert turn["exc_ph"] == "0"
        assert turn["first_at"] == "1700000000000"  # 首条时间不刷新
        assert turn["turn_id"] == msgid

    async def test_text_turn_not_overwritten(self, turn_env: Tuple[str, str]) -> None:
        """文本开回合：后续消息（含占位）均不覆盖摘要。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "何时发货？", "测试群A", is_placeholder=False)

        await state.on_customer_message(
            roomid, f"{msgid}-img", 1700000060000, "【图片】", "测试群A", is_placeholder=True
        )
        await state.on_customer_message(
            roomid, f"{msgid}-txt", 1700000070000, "补充说明", "测试群A", is_placeholder=False
        )

        turn = await read_turn(roomid)
        assert turn is not None and turn["excerpt"] == "何时发货？"

    async def test_backfill_once_then_stable(self, turn_env: Tuple[str, str]) -> None:
        """补位后摘要固化：重投同文本/再发新文本均不再次覆盖。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "[image]", "测试群A", is_placeholder=True)
        await state.on_customer_message(
            roomid, "m-first-text", 1700000060000, "第一条文本", "测试群A", is_placeholder=False
        )
        await state.on_customer_message(
            roomid, "m-second-text", 1700000070000, "第二条文本", "测试群A", is_placeholder=False
        )
        await state.on_customer_message(
            roomid, "m-first-text", 1700000060000, "第一条文本", "测试群A", is_placeholder=False
        )

        turn = await read_turn(roomid)
        assert turn is not None and turn["excerpt"] == "第一条文本"

    async def test_close_after_backfill_unaffected(self, turn_env: Tuple[str, str]) -> None:
        """补位回合照常闭合（墓碑防重开, 闭合后新回合重新计占位标记）。"""
        roomid, msgid = turn_env
        state = ReplyTimeoutState()
        await state.on_customer_message(roomid, msgid, 1700000000000, "【图片】", "测试群A", is_placeholder=True)
        await state.on_customer_message(roomid, "m-text", 1700000060000, "文本问题", "测试群A", is_placeholder=False)

        assert await state.on_valid_reply(roomid) is True
        reopened = await state.on_customer_message(
            roomid, msgid, 1700000000000, "【图片】", "测试群A", is_placeholder=True
        )
        assert reopened is False

        opened = await state.on_customer_message(
            roomid, "m-new", 1700000120000, "【图片】", "测试群A", is_placeholder=True
        )
        assert opened is True
        turn = await read_turn(roomid)
        assert turn is not None and turn["exc_ph"] == "1" and turn["excerpt"] == "【图片】"


class TestTimedOutScan:
    """reply_timeout_scan.lua：超时取出/一次标记/未超时不取/已提醒不重复/自愈。"""

    async def _open_turn(self, roomid: str, msgid: str, first_at: int) -> None:
        await ReplyTimeoutState().on_customer_message(roomid, msgid, first_at, "何时发货？", "测试群A")

    async def test_scan_returns_and_marks_once(self, turn_env: Tuple[str, str]) -> None:
        """超时回合: 取出即置已提醒, 二轮扫描不重复。"""
        roomid, msgid = turn_env
        now_ms = 1700000900000
        threshold = 900
        await self._open_turn(roomid, msgid, now_ms - (threshold + 60) * 1000)

        first = await ReplyTimeoutState().scan_timed_out(now_ms, threshold)
        second = await ReplyTimeoutState().scan_timed_out(now_ms, threshold)

        assert len(first) == 1
        hit = first[0]
        assert hit.roomid == roomid
        assert hit.excerpt == "何时发货？"
        assert hit.room_name == "测试群A"
        assert hit.first_at == now_ms - (threshold + 60) * 1000
        assert second == []
        turn = await read_turn(roomid)
        assert turn is not None and turn["reminded"] == "1"

    async def test_scan_under_threshold_not_returned(self, turn_env: Tuple[str, str]) -> None:
        """未超阈值: 不取出不标记。"""
        roomid, msgid = turn_env
        now_ms = 1700000900000
        threshold = 900
        await self._open_turn(roomid, msgid, now_ms - (threshold - 60) * 1000)

        result = await ReplyTimeoutState().scan_timed_out(now_ms, threshold)

        assert result == []
        turn = await read_turn(roomid)
        assert turn is not None and turn["reminded"] == "0"

    async def test_scan_selfheals_expired_member(self, turn_env: Tuple[str, str]) -> None:
        """索引残留（HASH 已过期）: 扫描顺手 ZREM, 索引自愈。"""
        roomid, _msgid = turn_env
        client = await get_redis_client()
        conn = await client.get_conn()
        await conn.zadd("rt:open", {roomid: 1700000000000})

        result = await ReplyTimeoutState().scan_timed_out(1700000900000, 900)

        assert result == []
        assert roomid not in await get_open_turn_roomids()


class TestTimedOutScanV2:
    """reply_timeout_scan_v2.lua：按人提醒语义（ru 列表返回 / rall 跳过 / 自愈）。"""

    async def _open(self, roomid: str, first_at: int) -> None:
        await ReplyTimeoutState().on_customer_message(roomid, f"m-{roomid}", first_at, "何时发货？", "测试群V2")

    async def test_scan_returns_reminded_list_and_rall_skips(self, turn_env: Tuple[str, str]) -> None:
        """已提醒甲的回合返回 ru 列表；全员完(rall)的回合不再返回。"""
        roomid, _msgid = turn_env
        state = ReplyTimeoutState()
        v2 = ReplyTimeoutStateV2()
        now_ms = 1700000900000
        await self._open(roomid, now_ms - 1000 * 1000)

        first = [t for t in await v2.scan_timed_out_v2(now_ms, 900 * 1000) if t.roomid == roomid]
        assert len(first) == 1 and first[0].reminded_wx == []

        await v2.mark_person_reminded(roomid, "staff_a")
        second = [t for t in await v2.scan_timed_out_v2(now_ms, 900 * 1000) if t.roomid == roomid]
        assert len(second) == 1 and second[0].reminded_wx == ["staff_a"]

        await v2.mark_all_reminded(roomid)
        third = [t for t in await v2.scan_timed_out_v2(now_ms, 900 * 1000) if t.roomid == roomid]
        assert third == []
        # 回合仍在开放索引（等有效回复闭合）, 旧 v1 扫描不再使用
        assert roomid in await get_open_turn_roomids()

    async def test_under_min_threshold_not_returned(self, turn_env: Tuple[str, str]) -> None:
        """低于最小档不返回（分档由 Python 判, Lua 只按 min 窗口取）。"""
        roomid, _msgid = turn_env
        v2 = ReplyTimeoutStateV2()
        now_ms = 1700000900000
        await self._open(roomid, now_ms - 300 * 1000)
        assert [t for t in await v2.scan_timed_out_v2(now_ms, 900 * 1000) if t.roomid == roomid] == []
        hits = [t for t in await v2.scan_timed_out_v2(now_ms, 300 * 1000) if t.roomid == roomid]
        assert len(hits) == 1
