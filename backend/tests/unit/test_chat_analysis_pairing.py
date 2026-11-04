#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_pairing.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: ReplyPairingService 纯函数单测 — 覆盖 spec 全部边界场景

from app.services.chat_analysis_pairing import ReplyPairingService


def _msg(msgid: str, sender_type: int, msgtime: int, content: str = "", from_user: str = "u") -> dict:
    return {
        "msgid": msgid,
        "sender_type": sender_type,
        "msgtime": msgtime,
        "content": content,
        "from_user": from_user,
    }


class TestReplyPairingService:
    def test_normal_reply_pairing(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "在吗", "cust"),
                _msg("s1", 2, 1_700_000_030_000, "在的", "staff"),
            ]
        )
        assert len(events) == 1
        ev = events[0]
        assert ev.bucket == "under_1"
        assert ev.reply_duration_seconds == 30
        assert ev.responder_type == 2
        assert ev.reply_msgid == "s1"

    def test_any_staff_first_reply_wins_over_later_robot(self) -> None:
        """任一员工首回复即配对终点（spec: timeout-any-staff-reply）——不再要求绑定并集，先到者胜。"""
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "在吗", "cust"),
                _msg("s1", 2, 1_700_000_060_000, "我来处理", "substitute_staff"),
                _msg("b1", 1, 1_700_000_120_000, "机器人应答", "bot"),
            ]
        )
        assert len(events) == 1
        ev = events[0]
        assert ev.responder_type == 2
        assert ev.reply_msgid == "s1"
        assert ev.reply_duration_seconds == 60

    def test_consecutive_customer_only_first_triggers(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "在吗", "cust"),
                _msg("c2", 3, 1_700_000_010_000, "我的订单呢", "cust"),
                _msg("c3", 3, 1_700_000_020_000, "催一下", "cust"),
                _msg("s1", 2, 1_700_000_030_000, "好的", "staff"),
            ]
        )
        assert len(events) == 1
        assert events[0].question_msgid == "c1"
        assert events[0].reply_msgid == "s1"
        assert events[0].reply_duration_seconds == 30

    def test_bot_reply_counts(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "你好", "cust"),
                _msg("b1", 1, 1_700_000_045_000, "已为您转接", "bot"),
            ]
        )
        assert len(events) == 1
        assert events[0].responder_type == 1
        assert events[0].bucket == "under_1"

    def test_no_reply_until_end_is_unanswered(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "在吗", "cust"),
                _msg("c2", 3, 1_700_000_020_000, "人呢", "cust"),
            ]
        )
        assert len(events) == 1
        assert events[0].bucket == "unanswered"
        assert events[0].reply_msgid is None
        assert events[0].reply_duration_seconds is None
        assert events[0].question_msgid == "c1"

    def test_empty_group(self) -> None:
        assert ReplyPairingService().pair([]) == []

    def test_single_non_customer_message(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair([_msg("s1", 2, 1_700_000_000_000, "大家好", "staff")])
        assert events == []

    def test_single_customer_message_no_reply(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair([_msg("c1", 3, 1_700_000_000_000, "在吗", "cust")])
        assert len(events) == 1
        assert events[0].bucket == "unanswered"

    def test_bucket_boundary_60s_goes_to_1_5(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
                _msg("s1", 2, 1_700_000_060_000, "a", "staff"),
            ]
        )
        assert events[0].bucket == "1_5"
        assert events[0].reply_duration_seconds == 60

    def test_bucket_boundary_300s_goes_to_5_15(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
                _msg("s1", 2, 1_700_000_300_000, "a", "staff"),
            ]
        )
        assert events[0].bucket == "5_15"

    def test_bucket_boundary_900s_goes_to_15_30(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
                _msg("s1", 2, 1_700_000_900_000, "a", "staff"),
            ]
        )
        assert events[0].bucket == "15_30"

    def test_bucket_boundary_1800s_goes_to_over_30(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
                _msg("s1", 2, 1_700_000_1_800_000, "a", "staff"),
            ]
        )
        assert events[0].bucket == "over_30"

    def test_slow_reply_15_30_still_counted_as_reply(self) -> None:
        """spec: 15-30 分钟仍算回复（仅是很慢），非 unanswered。"""
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
                _msg("s1", 2, 1_700_001_200_000, "a", "staff"),  # 1200s = 20 min
            ]
        )
        assert events[0].bucket == "15_30"
        assert events[0].reply_msgid == "s1"

    def test_multiple_turns(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("c1", 3, 1_700_000_000_000, "q1", "cust"),
                _msg("s1", 2, 1_700_000_010_000, "a1", "staff"),
                _msg("c2", 3, 1_700_000_020_000, "q2", "cust"),
                _msg("s2", 2, 1_700_000_030_000, "a2", "staff"),
            ]
        )
        assert len(events) == 2
        assert events[0].question_msgid == "c1"
        assert events[1].question_msgid == "c2"

    def test_unsorted_input_is_sorted_by_msgtime(self) -> None:
        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("s1", 2, 1_700_000_030_000, "a", "staff"),
                _msg("c1", 3, 1_700_000_000_000, "q", "cust"),
            ]
        )
        assert len(events) == 1
        assert events[0].question_msgid == "c1"
        assert events[0].reply_msgid == "s1"

    def test_slot_window_boundary_reply_crosses_slot_end(self) -> None:
        """根因复现（8/30 张志高）：18:20 提问在 day 窗口内、19:12 回复跨出窗口，
        配对仍产出 day 槽事件（窗口边界跨接）→ 消息计数必须经 extra_reply_msgids 补计。"""
        from datetime import datetime, timedelta, timezone

        cst = timezone(timedelta(hours=8))
        day = datetime(2026, 8, 30, tzinfo=cst)
        slot_start = int(datetime(2026, 8, 30, 9, 0, tzinfo=cst).timestamp() * 1000)
        slot_end = int(datetime(2026, 8, 30, 18, 30, tzinfo=cst).timestamp() * 1000)
        q_time = int(datetime(2026, 8, 30, 18, 20, tzinfo=cst).timestamp() * 1000)
        r_time = int(datetime(2026, 8, 30, 19, 12, 40, tzinfo=cst).timestamp() * 1000)  # 52分40秒后
        assert slot_start <= q_time <= slot_end  # 问题在窗口内
        assert r_time > slot_end  # 回复跨出窗口

        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("q1", 3, q_time, "订单什么时候发货", "cust"),
                _msg("r1", 2, r_time, "今天发出", "wx_zzg"),
            ],
            slot_start_ms=slot_start,
            slot_end_ms=slot_end,
        )
        assert len(events) == 1
        ev = events[0]
        assert ev.reply_msgid == "r1"
        assert ev.reply_duration_seconds == 3160  # 52分40秒
        assert ev.responder_type == 2

    def test_slot_window_outside_question_and_reply_skipped(self) -> None:
        """问题与回复均落在窗口外时不产出事件。"""
        from datetime import datetime, timedelta, timezone

        cst = timezone(timedelta(hours=8))
        slot_start = int(datetime(2026, 8, 30, 9, 0, tzinfo=cst).timestamp() * 1000)
        slot_end = int(datetime(2026, 8, 30, 18, 30, tzinfo=cst).timestamp() * 1000)
        q_time = int(datetime(2026, 8, 30, 8, 0, tzinfo=cst).timestamp() * 1000)
        r_time = int(datetime(2026, 8, 30, 8, 30, tzinfo=cst).timestamp() * 1000)

        svc = ReplyPairingService()
        events = svc.pair(
            [
                _msg("q1", 3, q_time, "早上的问题", "cust"),
                _msg("r1", 2, r_time, "早上的回复", "staff"),
            ],
            slot_start_ms=slot_start,
            slot_end_ms=slot_end,
        )
        assert events == []
