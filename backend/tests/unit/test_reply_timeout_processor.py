#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_reply_timeout_processor.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒消息处理器单测 — 消息分类驱动回合状态机 / 任一员工闭合口径 / 替回记录分流 / 时序处理
#        （spec: timeout-any-staff-reply「有效回复判定」「超时事件记录」；reply-timeout-reminder「消费幂等」）

from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

from app.repositories.room_binding import ResponderResolution
from app.services.reply_timeout_processor import ReplyTimeoutProcessor
from app.services.reply_timeout_state import is_placeholder_excerpt


class FakeState:
    """记录调用的状态机替身（签名与 ReplyTimeoutState.on_customer_message 一致, 含占位标记）。"""

    def __init__(self) -> None:
        self.customer_calls: List[Tuple[str, str, int, str, bool]] = []
        self.close_calls: List[str] = []

    async def on_customer_message(
        self,
        roomid: str,
        turn_id: str,
        first_at: int,
        excerpt: str,
        room_name: str,
        is_placeholder: bool = False,
    ) -> bool:
        self.customer_calls.append((roomid, turn_id, first_at, excerpt, is_placeholder))
        return True

    async def on_valid_reply(self, roomid: str) -> bool:
        self.close_calls.append(roomid)
        return True


class FakeDb(MagicMock):
    """execute 为 AsyncMock 的 db 替身（事件回填 UPDATE 可 await）。"""

    def __init__(self) -> None:
        super().__init__()
        self.execute = AsyncMock()


def _event(messages: List[Dict[str, Any]], roomid: str = "wr_1") -> Dict[str, Any]:
    return {
        "collect_date": "2026-10-27",
        "roomid": roomid,
        "room_name": "客户群A",
        "messages": messages,
        "last_seq": 100,
    }


def _msg(msgid: str, sender_type: int, from_user: str, msgtime: int, content: str = "内容") -> Dict[str, Any]:
    return {
        "msgid": msgid,
        "sender_type": sender_type,
        "from_user": from_user,
        "msgtime": msgtime,
        "msgtype": "text",
        "content": content,
    }


async def _run(
    messages: List[Dict[str, Any]], responders: Dict[str, ResponderResolution]
) -> Tuple[FakeState, Dict[str, int]]:
    state = FakeState()
    repo_cls = MagicMock()
    repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
    with patch("app.services.reply_timeout_processor.RoomBindingRepository", repo_cls):
        summary = await ReplyTimeoutProcessor(state=state, db=FakeDb()).process_event(_event(messages))
    return state, summary


class TestClassification:
    """分类：客户侧 / 机器人 / 绑定员工 / 替回员工（任一我方侧均闭合回合）。"""

    async def test_customer_message_opens_turn(self) -> None:
        """客户消息（类型3）：开回合（msgid 作幂等键, content 作摘要）。"""
        state, summary = await _run([_msg("m1", 3, "ext_a", 1760000000000, "何时发货？")], {})

        assert state.customer_calls == [("wr_1", "m1", 1760000000000, "何时发货？", False)]
        assert state.close_calls == []
        assert summary["customer"] == 1

    async def test_image_message_flags_placeholder(self) -> None:
        """图片消息（content 为占位标签）：开回合且 is_placeholder=True（spec: timeout-message-context）。"""
        image_msg = _msg("m1", 3, "ext_a", 1760000000000, content="【图片】")
        image_msg["msgtype"] = "image"
        state, _ = await _run([image_msg], {})

        assert state.customer_calls == [("wr_1", "m1", 1760000000000, "【图片】", True)]

    async def test_text_then_placeholder_backfill_flags(self) -> None:
        """图片开回合 + 文本归入：第二次调用 is_placeholder=False（触发 Lua 补位）。"""
        image_msg = _msg("m1", 3, "ext_a", 1760000000000, content="【图片】")
        image_msg["msgtype"] = "image"
        state, _ = await _run(
            [image_msg, _msg("m2", 3, "ext_a", 1760000060000, "订单不显示更新变动商品")],
            {},
        )

        assert [c[4] for c in state.customer_calls] == [True, False]
        assert [c[3] for c in state.customer_calls] == ["【图片】", "订单不显示更新变动商品"]

    async def test_unknown_sender_treated_as_customer(self) -> None:
        """未知类型（4）：视同客户侧开回合。"""
        state, _ = await _run([_msg("m1", 4, "someone", 1760000000000)], {})

        assert len(state.customer_calls) == 1

    async def test_robot_reply_closes_turn(self) -> None:
        """机器人回复（类型1）：无条件闭合回合（不依赖绑定）。"""
        state, summary = await _run(
            [
                _msg("m1", 3, "ext_a", 1760000000000),
                _msg("m2", 1, "robot_wx", 1760000030000),
            ],
            {},
        )

        assert state.close_calls == ["wr_1"]
        assert summary["valid_reply"] == 1

    async def test_bound_staff_reply_closes_turn(self) -> None:
        """绑定并集内员工回复（类型2）：闭合回合。"""
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1})
        }
        state, summary = await _run(
            [
                _msg("m1", 3, "ext_a", 1760000000000),
                _msg("m2", 2, "staff_a", 1760000030000),
            ],
            responders,
        )

        assert state.close_calls == ["wr_1"]
        assert summary["valid_reply"] == 1

    async def test_substitute_staff_reply_closes_and_removes_records(self) -> None:
        """非绑定员工（替回）回复：闭合回合且**移除**该回合超时记录，不回填已回复（spec: timeout-any-staff-reply）。"""
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1})
        }
        state = FakeState()
        processor = ReplyTimeoutProcessor(state=state, db=FakeDb())
        processor._mark_events_replied = AsyncMock()
        processor._remove_pending_events = AsyncMock()
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        with patch("app.services.reply_timeout_processor.RoomBindingRepository", repo_cls):
            summary = await processor.process_event(
                _event([_msg("m1", 3, "ext_a", 1760000000000), _msg("m2", 2, "staff_other", 1760000030000)])
            )

        assert state.close_calls == ["wr_1"]  # 替回同样闭合回合（本轮及后续扫描不再检出）
        assert summary["valid_reply"] == 1 and summary["substitute_reply"] == 1
        processor._remove_pending_events.assert_awaited_once_with("wr_1")  # 已提醒的记录被移除
        processor._mark_events_replied.assert_not_awaited()

    async def test_bound_staff_reply_marks_replied(self) -> None:
        """绑定员工回复：闭合回合且记录回填已回复（现状保持）。"""
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1})
        }
        state = FakeState()
        processor = ReplyTimeoutProcessor(state=state, db=FakeDb())
        processor._mark_events_replied = AsyncMock()
        processor._remove_pending_events = AsyncMock()
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        with patch("app.services.reply_timeout_processor.RoomBindingRepository", repo_cls):
            summary = await processor.process_event(
                _event([_msg("m1", 3, "ext_a", 1760000000000), _msg("m2", 2, "staff_a", 1760000030000)])
            )

        assert state.close_calls == ["wr_1"]
        assert summary["substitute_reply"] == 0
        processor._mark_events_replied.assert_awaited_once_with("wr_1", 1760000030000)
        processor._remove_pending_events.assert_not_awaited()


class TestOrderingAndIdempotency:
    """时序与幂等语义（状态机层面吸收重复）。"""

    async def test_reply_without_open_turn_is_noop_close(self) -> None:
        """回复先于客户消息（无开放回合）：闭合调用幂等 no-op，后续客户消息照常开回合。"""
        state, _ = await _run(
            [
                _msg("m1", 1, "robot_wx", 1760000000000),
                _msg("m2", 3, "ext_a", 1760000030000),
            ],
            {},
        )

        assert state.close_calls == ["wr_1"]  # 幂等闭合（状态机 no-op）
        assert len(state.customer_calls) == 1

    async def test_messages_sorted_by_msgtime(self) -> None:
        """乱序到达的消息按 msgtime 时间序处理。"""
        state, _ = await _run(
            [
                _msg("m2", 3, "ext_a", 1760000030000, "第二条"),
                _msg("m1", 3, "ext_a", 1760000000000, "第一条"),
            ],
            {},
        )

        assert [c[1] for c in state.customer_calls] == ["m1", "m2"]

    async def test_duplicate_event_replays_same_calls(self) -> None:
        """同一事件重投：处理器层面重复调用由状态机幂等吸收（同 msgid 开回合/无回合闭合均为 no-op）。"""
        messages = [
            _msg("m1", 3, "ext_a", 1760000000000),
            _msg("m2", 1, "robot_wx", 1760000030000),
        ]
        responders: Dict[str, ResponderResolution] = {}
        state1, _ = await _run(messages, responders)
        state2, _ = await _run(messages, responders)

        assert state1.customer_calls == state2.customer_calls
        assert state1.close_calls == state2.close_calls

    async def test_non_text_content_falls_back_to_msgtype(self) -> None:
        """非文本消息（content 空）：摘要回退为 [msgtype]。"""
        state, _ = await _run([_msg("m1", 3, "ext_a", 1760000000000, content="")], {})

        assert state.customer_calls[0][3] == "[text]"


class TestIsPlaceholderExcerpt:
    """占位摘要判定纯函数（spec: timeout-message-context）。"""

    def test_empty_content_is_placeholder(self) -> None:
        """空内容（含纯空白）视为占位。"""
        assert is_placeholder_excerpt("", "image") is True
        assert is_placeholder_excerpt("   ", "voice") is True

    def test_normalized_labels_are_placeholders(self) -> None:
        """采集侧规范化占位标签命中集合。"""
        for label in ("【图片】", "【语音】", "【视频】", "【文件】"):
            assert is_placeholder_excerpt(label, "image") is True

    def test_msgtype_fallback_forms_are_placeholders(self) -> None:
        """【msgtype】/[msgtype] 兜底形态命中（未知类型兜底覆盖）。"""
        assert is_placeholder_excerpt("【markdown】", "markdown") is True
        assert is_placeholder_excerpt("[image]", "image") is True

    def test_text_content_is_not_placeholder(self) -> None:
        """正常文本内容不占位。"""
        assert is_placeholder_excerpt("订单不显示更新变动商品", "text") is False
        assert is_placeholder_excerpt("【重要】请尽快处理", "text") is False
        assert is_placeholder_excerpt("是", "text") is False
