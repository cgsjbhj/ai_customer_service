#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_attribution_strategy.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 归责策略单测 — 独占个人归责 / 共享首响归属+团队漏接 / 去重群数 / 时长统计

from app.services.attribution_strategy import (
    MODE_EXCLUSIVE,
    MODE_SHARED,
    AttributionEvent,
    AttributionStrategyFactory,
    _reply_time_bucket,
)


def _ev(**kw) -> AttributionEvent:
    base = dict(
        staff_id=None,
        staff_name=None,
        department_id=None,
        responder_wx_user_id=None,
        roomid="r",
        responsibility_mode=MODE_EXCLUSIVE,
        reply_duration_seconds=None,
        is_timeout=None,
        responder_type=None,
        assigned_staff_id=None,
    )
    base.update(kw)
    return AttributionEvent(**base)


def test_exclusive_personal_attribution_and_distinct_rooms() -> None:
    """独占组：已回复按回复人归属、同群去重计回复量、未回复归 assigned_staff_id 个人漏接。"""
    events = [
        _ev(
            staff_id=1,
            staff_name="A",
            department_id=10,
            responder_wx_user_id="wx_a",
            roomid="r1",
            reply_duration_seconds=60,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(
            staff_id=1,
            staff_name="A",
            department_id=10,
            responder_wx_user_id="wx_a",
            roomid="r1",
            reply_duration_seconds=1000,
            is_timeout=True,
            responder_type=2,
        ),
        _ev(
            staff_id=1,
            staff_name="A",
            department_id=10,
            responder_wx_user_id="wx_a",
            roomid="r2",
            reply_duration_seconds=120,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(reply_duration_seconds=None, assigned_staff_id=1, responder_type=None),
    ]
    strategy = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE)
    result = strategy.aggregate(events, {"wx_a": 25}, {10: "售前"})

    assert result["coverage"] == {
        "total_event_count": 4,
        "answered_count": 3,
        "miss_count": 1,
        "bot_event_count": 0,
        "unmatched_staff_event_count": 0,
    }
    assert len(result["departments"]) == 1
    dept = result["departments"][0]
    assert dept["department_id"] == 10
    assert dept["department_name"] == "售前"
    staff = dept["staffs"][0]
    # 同群 r1 两条只计一次 → 回复量=2（r1+r2）
    assert staff["staff_id"] == 1
    assert staff["replied_room_count"] == 2
    assert staff["message_count"] == 25
    assert staff["timeout_count"] == 1
    assert staff["timeout_rate"] == round(1 / 3, 4)
    assert staff["miss_count"] == 1
    assert staff["median_reply_seconds"] == 120.0
    assert staff["avg_reply_seconds"] == 393.3
    assert staff["p90_reply_seconds"] == 824.0
    # 细分分桶：60s→0-5分、120s→0-5分、1000s→15-30分
    assert staff["reply_time_buckets"] == {
        "under_5": 2,
        "5_10": 0,
        "10_15": 0,
        "15_30": 1,
        "over_30": 0,
    }
    assert result["unassigned_department_staffs"] == []


def test_shared_first_response_attribution_and_team_miss() -> None:
    """共享组：首回复人记个人贡献；全员未回复计团队漏接，不摊个人。"""
    events = [
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=2,
            staff_name="B",
            responder_wx_user_id="wx_b",
            roomid="g1",
            reply_duration_seconds=60,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=3,
            staff_name="C",
            responder_wx_user_id="wx_c",
            roomid="g1",
            reply_duration_seconds=200,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(
            responsibility_mode=MODE_SHARED,
            reply_duration_seconds=None,
            responder_type=None,
        ),
    ]
    strategy = AttributionStrategyFactory.resolve(MODE_SHARED)
    result = strategy.aggregate(events, {"wx_b": 10, "wx_c": 5}, {})

    assert result["coverage"] == {
        "total_event_count": 3,
        "individual_contrib_count": 2,
        "team_miss_count": 1,
        "bot_event_count": 0,
        "unmatched_staff_event_count": 0,
    }
    # 团队漏接不计入任何个人贡献
    contrib = {c["staff_id"]: c for c in result["individual_contrib"]}
    assert set(contrib) == {2, 3}
    assert contrib[2]["first_response_count"] == 1
    assert contrib[2]["replied_room_count"] == 1
    assert contrib[2]["message_count"] == 10
    assert contrib[3]["message_count"] == 5
    # 团队级 P50/P90 + 漏接率
    team = result["team"]
    assert team["team_miss_count"] == 1
    assert team["team_miss_rate"] == round(1 / 3, 4)
    assert team["first_response_p50_seconds"] == 130.0  # median([60,200])
    assert team["first_response_p90_seconds"] == 186.0  # 线性插值
    # 个人首响贡献细分分桶：60s→0-5分；200s→0-5分
    assert contrib[2]["reply_time_buckets"]["under_5"] == 1
    assert contrib[3]["reply_time_buckets"]["under_5"] == 1


def test_reply_time_bucket_boundaries() -> None:
    """细分分桶边界归上界：300s 归 5_10、600s 归 10_15、900s 归 15_30、1800s 归 over_30。"""
    assert _reply_time_bucket(0) == "under_5"
    assert _reply_time_bucket(299) == "under_5"
    assert _reply_time_bucket(300) == "5_10"
    assert _reply_time_bucket(599) == "5_10"
    assert _reply_time_bucket(600) == "10_15"
    assert _reply_time_bucket(900) == "15_30"
    assert _reply_time_bucket(1799) == "15_30"
    assert _reply_time_bucket(1800) == "over_30"
    assert _reply_time_bucket(99999) == "over_30"


def test_exclusive_empty_events() -> None:
    """空事件返回零值覆盖与空分组。"""
    result = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE).aggregate([], {}, {})
    assert result["coverage"]["total_event_count"] == 0
    assert result["departments"] == []
    assert result["unassigned_department_staffs"] == []


def test_shared_team_miss_only() -> None:
    """共享组全是团队漏接时，个人贡献为空，团队漏接率 100%。"""
    events = [
        _ev(
            responsibility_mode=MODE_SHARED,
            reply_duration_seconds=None,
            responder_type=None,
        )
    ]
    result = AttributionStrategyFactory.resolve(MODE_SHARED).aggregate(events, {}, {})
    assert result["coverage"]["team_miss_count"] == 1
    assert result["individual_contrib"] == []
    assert result["team"]["team_miss_rate"] == 1.0
