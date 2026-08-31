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
            department_id=20,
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
            department_id=20,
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
    assert contrib[2]["department_id"] == 20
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


# ─ 未分配部门员工不纳入双轨统计 ─────────────────────────────────


def test_exclusive_drops_unassigned_department_staff() -> None:
    """独占轨：无部门员工（含纯漏接经 assigned_staff_id 建档者）不出现在任何分组。"""
    events = [
        # 有部门员工：正常进入部门分组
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
        # 已回答但无部门 → 过滤
        _ev(
            staff_id=2,
            staff_name="无部门B",
            department_id=None,
            responder_wx_user_id="wx_b",
            roomid="r1",
            reply_duration_seconds=100,
            is_timeout=False,
            responder_type=2,
        ),
        # 纯漏接（assigned_staff_id 无部门快照）→ 过滤
        _ev(reply_duration_seconds=None, assigned_staff_id=3, responder_type=None),
    ]
    result = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE).aggregate(events, {"wx_a": 1, "wx_b": 2}, {10: "售前"})

    # 仅保留有部门员工；unassigned 恒为空列表
    assert result["unassigned_department_staffs"] == []
    assert len(result["departments"]) == 1
    staffs = result["departments"][0]["staffs"]
    assert [s["staff_id"] for s in staffs] == [1]
    # 覆盖计数仍统计全部事件（含被过滤员工的事件）
    assert result["coverage"]["answered_count"] == 2
    assert result["coverage"]["miss_count"] == 1


def test_exclusive_miss_only_staff_with_later_department_merge() -> None:
    """独占轨：漏接与已回答同属一员工时，部门快照由已回答事件补齐，不被误过滤。"""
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
        # 同员工的漏接事件（assigned_staff_id=1）不带部门，但员工条目已有部门
        _ev(reply_duration_seconds=None, assigned_staff_id=1, responder_type=None),
    ]
    result = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE).aggregate(events, {"wx_a": 1}, {10: "售前"})
    staffs = result["departments"][0]["staffs"]
    assert [s["staff_id"] for s in staffs] == [1]
    assert staffs[0]["miss_count"] == 1
    assert staffs[0]["replied_room_count"] == 1


def test_shared_contrib_drops_unassigned_department_staff() -> None:
    """共享轨：个人首响贡献仅保留有部门员工；无部门首响员工被过滤。"""
    events = [
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=2,
            staff_name="B",
            department_id=20,
            responder_wx_user_id="wx_b",
            roomid="g1",
            reply_duration_seconds=60,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=3,
            staff_name="无部门C",
            department_id=None,
            responder_wx_user_id="wx_c",
            roomid="g1",
            reply_duration_seconds=200,
            is_timeout=False,
            responder_type=2,
        ),
    ]
    result = AttributionStrategyFactory.resolve(MODE_SHARED).aggregate(events, {"wx_b": 1, "wx_c": 2}, {})
    assert [c["staff_id"] for c in result["individual_contrib"]] == [2]
    assert result["individual_contrib"][0]["department_id"] == 20
    # 覆盖计数仍含被过滤员工的首响事件
    assert result["coverage"]["individual_contrib_count"] == 2


def test_shared_contrib_department_backfilled_from_later_event() -> None:
    """共享轨：同员工首事件缺部门、后续事件带部门时取首个非空值，不被过滤。"""
    events = [
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=2,
            staff_name="B",
            department_id=None,
            responder_wx_user_id="wx_b",
            roomid="g1",
            reply_duration_seconds=60,
            is_timeout=False,
            responder_type=2,
        ),
        _ev(
            responsibility_mode=MODE_SHARED,
            staff_id=2,
            staff_name="B",
            department_id=20,
            responder_wx_user_id="wx_b",
            roomid="g2",
            reply_duration_seconds=90,
            is_timeout=False,
            responder_type=2,
        ),
    ]
    result = AttributionStrategyFactory.resolve(MODE_SHARED).aggregate(events, {"wx_b": 3}, {})
    contrib = result["individual_contrib"]
    assert [c["staff_id"] for c in contrib] == [2]
    assert contrib[0]["department_id"] == 20
    assert contrib[0]["replied_room_count"] == 2
