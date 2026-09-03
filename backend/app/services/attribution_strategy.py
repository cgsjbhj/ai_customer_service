#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: attribution_strategy.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 员工时效归责策略（Strategy 模式）— 独占个人归责 / 共享首响归属 + 团队漏接

from dataclasses import dataclass
from datetime import date
from statistics import mean, median
from typing import Any, Dict, List, Optional, Tuple

MODE_EXCLUSIVE = "exclusive"
MODE_SHARED = "shared"

# 员工级细分回复时长分桶（秒边界，左闭右开）：<5min / 5-10min / 10-15min / 15-30min / 30min+
REPLY_TIME_BUCKETS: Tuple[Tuple[str, int], ...] = (
    ("under_5", 300),
    ("5_10", 600),
    ("10_15", 900),
    ("15_30", 1800),
    ("over_30", None),
)


def _reply_time_bucket(seconds: int) -> Optional[str]:
    """
    按秒数归入员工级细分分桶，边界归上界（300s 归 5_10）。

    :param seconds: 回复等待时长（秒）
    :type seconds: int
    :return: 分桶名
    :rtype: Optional[str]
    """
    for name, upper in REPLY_TIME_BUCKETS:
        if upper is None or seconds < upper:
            return name
    return None


def _bucketize(durations: List[int]) -> Dict[str, int]:
    """
    把已回复等待时长列表统计为细分分桶计数（键覆盖全部分桶，缺省补 0）。

    :param durations: 已回复等待时长列表
    :type durations: List[int]
    :return: 分桶名 → 计数
    :rtype: Dict[str, int]
    """
    counts: Dict[str, int] = {name: 0 for name, _ in REPLY_TIME_BUCKETS}
    for seconds in durations:
        name = _reply_time_bucket(seconds)
        if name is not None:
            counts[name] += 1
    return counts


@dataclass
class AttributionEvent:
    """
    归责聚合用的事件轻量视图（从 reply_events 投影）。

    :ivar staff_id: 回复人员工 ID（已回复且命中员工表）
    :ivar staff_name: 回复人姓名快照
    :ivar department_id: 回复人部门 ID 快照
    :ivar responder_wx_user_id: 人工回复人企微 userid（未匹配员工时用于治理）
    :ivar roomid: 群 ID（用于去重群数=回复量）
    :ivar responsibility_mode: 负责模式快照 exclusive/shared/None
    :ivar reply_duration_seconds: 回复等待时长（秒；未回复为 None）
    :ivar is_timeout: 是否超时（未回复为 None）
    :ivar responder_type: 回复人类型 1=机器人/2=员工/None=未回复
    :ivar assigned_staff_id: 指派负责人（独占群单人时回填，未回复归个人用）
    :ivar report_date: 事件所属报告日期（月报群·日口径去重键用；日报单槽聚合不依赖）
    """

    staff_id: Optional[int]
    staff_name: Optional[str]
    department_id: Optional[int]
    responder_wx_user_id: Optional[str]
    roomid: str
    responsibility_mode: Optional[str]
    reply_duration_seconds: Optional[int]
    is_timeout: Optional[bool]
    responder_type: Optional[int]
    assigned_staff_id: Optional[int]
    report_date: Optional[date] = None


def _percentile(values: List[int], pct: float) -> Optional[float]:
    """
    线性插值分位数。

    :param values: 数值列表
    :type values: List[int]
    :param pct: 分位（0-100）
    :type pct: float
    :return: 分位值；空列表为 None
    :rtype: Optional[float]
    """
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo))


def _duration_stats(durations: List[int]) -> Dict[str, Any]:
    """
    返回平均/中位数/P90（秒）。

    :param durations: 已回复等待时长列表
    :type durations: List[int]
    :return: 统计字典
    :rtype: Dict[str, Any]
    """
    if not durations:
        return {
            "avg_reply_seconds": 0,
            "median_reply_seconds": None,
            "p90_reply_seconds": None,
        }
    return {
        "avg_reply_seconds": round(mean(durations), 1),
        "median_reply_seconds": round(median(durations), 1),
        "p90_reply_seconds": round(_percentile(durations, 90) or 0, 1),
    }


def _rate(num: int, denom: int) -> float:
    """比率（分母为 0 时返回 0.0）。"""
    return round(num / denom, 4) if denom else 0.0


class AttributionStrategy:
    """归责策略基类：按本模式时效语义聚合事件。"""

    mode: str = ""

    def aggregate(
        self,
        events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
        dept_name_map: Dict[int, str],
        distinct_by_day: bool = False,
    ) -> Dict[str, Any]:
        """
        聚合本模式事件为双轨结构中的一轨。

        :param events: 本模式的全部事件
        :type events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :param dept_name_map: 部门 ID → 名称
        :type dept_name_map: Dict[int, str]
        :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)；
            False（默认，日报）去重键为群id
        :type distinct_by_day: bool
        :return: 该轨聚合结果
        :rtype: Dict[str, Any]
        """
        raise NotImplementedError


class ExclusiveAttribution(AttributionStrategy):
    """
    独占组归责：已回复归属回复人个人；未回复归属 ``assigned_staff_id``（个人漏接）。
    """

    mode = MODE_EXCLUSIVE

    def aggregate(
        self,
        events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
        dept_name_map: Dict[int, str],
        distinct_by_day: bool = False,
    ) -> Dict[str, Any]:
        """
        独占轨聚合：已回复归个人、未回复归 assigned_staff_id 漏接，按部门分组。

        未分配部门员工（department_id 为空，含纯漏接无部门快照者）不纳入统计：
        ``unassigned_department_staffs`` 字段保留但恒为空（兼容历史 JSON 消费端）。

        :param events: 独占模式全部事件
        :type events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :param dept_name_map: 部门 ID → 名称
        :type dept_name_map: Dict[int, str]
        :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)；
            False（默认，日报）去重键为群id
        :type distinct_by_day: bool
        :return: {coverage, departments, unassigned_department_staffs}
        :rtype: Dict[str, Any]
        """
        answered = [e for e in events if e.reply_duration_seconds is not None and e.staff_id is not None]
        missed = [e for e in events if e.reply_duration_seconds is None and e.assigned_staff_id is not None]
        bot_count = sum(1 for e in events if e.responder_type == 1)
        unmatched = [
            e for e in events if e.reply_duration_seconds is not None and e.staff_id is None and e.responder_type == 2
        ]

        per_staff: Dict[int, Dict[str, Any]] = {}

        def ensure(sid: int, name: Optional[str], dept: Optional[int], wx: Optional[str]) -> Dict[str, Any]:
            entry = per_staff.get(sid)
            if entry is None:
                entry = {
                    "staff_id": sid,
                    "staff_name": name,
                    "department_id": dept,
                    "responder_wx_user_id": wx,
                    "replied_rooms": set(),
                    "durations": [],
                    "timeout_count": 0,
                    "miss_count": 0,
                }
                per_staff[sid] = entry
            # 已回复事件带更完整的 name/dept/wx，优先补齐
            if name and not entry["staff_name"]:
                entry["staff_name"] = name
            if dept is not None and entry["department_id"] is None:
                entry["department_id"] = dept
            if wx and not entry["responder_wx_user_id"]:
                entry["responder_wx_user_id"] = wx
            return entry

        for e in answered:
            entry = ensure(e.staff_id, e.staff_name, e.department_id, e.responder_wx_user_id)
            entry["replied_rooms"].add((e.report_date, e.roomid) if distinct_by_day else e.roomid)
            entry["durations"].append(e.reply_duration_seconds)
            if e.is_timeout:
                entry["timeout_count"] += 1
        for e in missed:
            entry = ensure(e.assigned_staff_id, None, None, None)
            entry["miss_count"] += 1

        staff_items: List[Dict[str, Any]] = []
        for entry in per_staff.values():
            # 未分配部门员工不纳入双轨统计（含纯漏接经 assigned_staff_id 建档、无部门快照者）
            if entry["department_id"] is None:
                continue
            answered_n = len(entry["durations"])
            staff_items.append(
                {
                    "staff_id": entry["staff_id"],
                    "staff_name": entry["staff_name"],
                    "department_id": entry["department_id"],
                    "responder_wx_user_id": entry["responder_wx_user_id"],
                    "replied_room_count": len(entry["replied_rooms"]),
                    "message_count": message_count_by_wx.get(entry["responder_wx_user_id"], 0),
                    **_duration_stats(entry["durations"]),
                    "reply_time_buckets": _bucketize(entry["durations"]),
                    "timeout_count": entry["timeout_count"],
                    "timeout_rate": _rate(entry["timeout_count"], answered_n),
                    "miss_count": entry["miss_count"],
                }
            )

        departments, unassigned = _group_by_department(staff_items, dept_name_map)
        return {
            "coverage": {
                "total_event_count": len(events),
                "answered_count": len(answered),
                "miss_count": len(missed),
                "bot_event_count": bot_count,
                "unmatched_staff_event_count": len(unmatched),
            },
            "departments": departments,
            "unassigned_department_staffs": unassigned,
        }


class SharedAttribution(AttributionStrategy):
    """
    共享组归责：回合归属首个值班回复人（首响归属，记个人贡献）；
    全员未回复计团队协同漏接（不摊个人）。
    """

    mode = MODE_SHARED

    def aggregate(
        self,
        events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
        dept_name_map: Dict[int, str],
        distinct_by_day: bool = False,
    ) -> Dict[str, Any]:
        """
        共享轨聚合：首响归属记个人贡献；全员未回复计团队漏接。
        个人首响贡献仅保留有部门归属的员工（未分配部门员工不纳入双轨统计）。

        :param events: 共享模式全部事件
        :type events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :param dept_name_map: 部门 ID → 名称
        :type dept_name_map: Dict[int, str]
        :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)；
            False（默认，日报）去重键为群id
        :type distinct_by_day: bool
        :return: {coverage, team, individual_contrib}
        :rtype: Dict[str, Any]
        """
        answered = [e for e in events if e.reply_duration_seconds is not None and e.staff_id is not None]
        team_miss = [e for e in events if e.reply_duration_seconds is None]
        bot_count = sum(1 for e in events if e.responder_type == 1)
        unmatched = [
            e for e in events if e.reply_duration_seconds is not None and e.staff_id is None and e.responder_type == 2
        ]

        # 团队级：已回复等待时长 P50/P90 + 协同漏接率
        team_durations = [e.reply_duration_seconds for e in answered]
        team_miss_count = len(team_miss)
        return {
            "coverage": {
                "total_event_count": len(events),
                "individual_contrib_count": len(answered),
                "team_miss_count": team_miss_count,
                "bot_event_count": bot_count,
                "unmatched_staff_event_count": len(unmatched),
            },
            "team": {
                "first_response_p50_seconds": round(_percentile(team_durations, 50) or 0, 1),
                "first_response_p90_seconds": round(_percentile(team_durations, 90) or 0, 1),
                "team_miss_count": team_miss_count,
                "team_miss_rate": _rate(team_miss_count, len(events)),
            },
            "individual_contrib": _individual_contrib(answered, message_count_by_wx, distinct_by_day),
        }


def _individual_contrib(
    answered: List[AttributionEvent],
    message_count_by_wx: Dict[Optional[str], int],
    distinct_by_day: bool = False,
) -> List[Dict[str, Any]]:
    """
    共享组个人首响贡献：按首回复人聚合；未分配部门员工（department_id 为空）不纳入统计。

    :param answered: 已回复且匹配员工的首响事件
    :type answered: List[AttributionEvent]
    :param message_count_by_wx: wx_user_id → 时段内发送消息量
    :type message_count_by_wx: Dict[Optional[str], int]
    :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)；
        False（默认，日报）去重键为群id
    :type distinct_by_day: bool
    :return: 个人首响贡献列表
    :rtype: List[Dict[str, Any]]
    """
    per_staff: Dict[int, Dict[str, Any]] = {}
    for e in answered:
        entry = per_staff.get(e.staff_id)
        if entry is None:
            entry = {
                "staff_id": e.staff_id,
                "staff_name": e.staff_name,
                "department_id": e.department_id,
                "responder_wx_user_id": e.responder_wx_user_id,
                "replied_rooms": set(),
                "durations": [],
                "timeout_count": 0,
            }
            per_staff[e.staff_id] = entry
        if entry["department_id"] is None and e.department_id is not None:
            entry["department_id"] = e.department_id
        entry["replied_rooms"].add((e.report_date, e.roomid) if distinct_by_day else e.roomid)
        entry["durations"].append(e.reply_duration_seconds)
        if e.is_timeout:
            entry["timeout_count"] += 1
    items: List[Dict[str, Any]] = []
    for entry in per_staff.values():
        # 未分配部门员工不纳入双轨统计
        if entry["department_id"] is None:
            continue
        answered_n = len(entry["durations"])
        items.append(
            {
                "staff_id": entry["staff_id"],
                "staff_name": entry["staff_name"],
                "department_id": entry["department_id"],
                "responder_wx_user_id": entry["responder_wx_user_id"],
                "replied_room_count": len(entry["replied_rooms"]),
                "first_response_count": answered_n,
                "message_count": message_count_by_wx.get(entry["responder_wx_user_id"], 0),
                **_duration_stats(entry["durations"]),
                "reply_time_buckets": _bucketize(entry["durations"]),
                "timeout_count": entry["timeout_count"],
                "timeout_rate": _rate(entry["timeout_count"], answered_n),
            }
        )
    return items


def _group_by_department(
    staff_items: List[Dict[str, Any]], dept_name_map: Dict[int, str]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    按部门分组已归属员工，单列未分配部门员工。

    :param staff_items: 独占轨员工条目
    :type staff_items: List[Dict[str, Any]]
    :param dept_name_map: 部门 ID → 名称
    :type dept_name_map: Dict[int, str]
    :return: (部门分组列表, 未分配部门员工列表)
    :rtype: Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]
    """
    grouped: Dict[int, Dict[str, Any]] = {}
    unassigned: List[Dict[str, Any]] = []
    for item in staff_items:
        compact = {
            "staff_id": item["staff_id"],
            "staff_name": item["staff_name"],
            "responder_wx_user_id": item.get("responder_wx_user_id"),
            "replied_room_count": item["replied_room_count"],
            "message_count": item["message_count"],
            "avg_reply_seconds": item["avg_reply_seconds"],
            "median_reply_seconds": item["median_reply_seconds"],
            "p90_reply_seconds": item["p90_reply_seconds"],
            "reply_time_buckets": item.get("reply_time_buckets", {}),
            "timeout_count": item["timeout_count"],
            "timeout_rate": item["timeout_rate"],
            "miss_count": item["miss_count"],
        }
        dept_id = item["department_id"]
        if dept_id is None:
            unassigned.append(compact)
            continue
        entry = grouped.setdefault(
            dept_id,
            {
                "department_id": dept_id,
                "department_name": dept_name_map.get(dept_id, ""),
                "staffs": [],
            },
        )
        entry["staffs"].append(compact)
    departments = sorted(grouped.values(), key=lambda d: d["department_id"])
    return departments, unassigned


class AttributionStrategyFactory:
    """按负责模式选择归责策略。"""

    _strategies: Dict[str, AttributionStrategy] = {
        MODE_EXCLUSIVE: ExclusiveAttribution(),
        MODE_SHARED: SharedAttribution(),
    }

    @classmethod
    def resolve(cls, mode: str) -> AttributionStrategy:
        """
        :param mode: exclusive / shared
        :type mode: str
        :return: 对应归责策略
        :rtype: AttributionStrategy
        """
        return cls._strategies[mode]
