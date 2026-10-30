#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_rules.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时提醒规则引擎 — 分人分档解析（spec: reply-timeout-reminder「超时判定」v2）：
#        规则 = {名称, 负责人集合, 阈值秒, 可选群名关键词, 可选生效时段, 可选通知对象}；
#        每人取适用规则最小阈值，无命中回落全局默认；含结束语白名单判定（纯函数）。

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# ── 结束语预置词库（与报告收尾话术口径对齐, 控制中心可再补充自定义） ──
PRESET_WHITELIST_WORDS: Tuple[str, ...] = (
    "好的",
    "好滴",
    "好呢",
    "嗯",
    "嗯嗯",
    "哦",
    "OK",
    "ok",
    "okay",
    "可以",
    "收到",
    "谢谢",
    "感谢",
    "明白了",
    "了解了",
    "辛苦了",
)

WHITELIST_MODE_CONTAINS = "contains"
WHITELIST_MODE_EXACT = "exact"


def parse_weekday(now: datetime) -> int:
    """
    当前星期（周一=1 … 周日=7）。

    :param now: 当前时间
    :type now: datetime
    :return: 星期序号
    :rtype: int
    """
    return now.isoweekday()


def _in_schedule(rule: Dict[str, Any], now: datetime) -> bool:
    """
    判定当前是否在规则生效时段内（无 schedule 视为全天候）。

    :param rule: 规则字典
    :type rule: Dict[str, Any]
    :param now: 当前时间
    :type now: datetime
    :return: 是否生效
    :rtype: bool
    """
    schedule = rule.get("schedule")
    if not schedule:
        return True
    weekdays = schedule.get("weekdays")
    if isinstance(weekdays, list) and weekdays and parse_weekday(now) not in weekdays:
        return False
    start = str(schedule.get("start", "") or "")
    end = str(schedule.get("end", "") or "")
    if start and end:
        hhmm = now.strftime("%H:%M")
        if not (start <= hhmm <= end):
            return False
    return True


def resolve_tiers(
    room_name: str,
    bound_staff: List[str],
    rules: List[Dict[str, Any]],
    now: datetime,
    default_threshold: int,
) -> Dict[str, Tuple[int, str, Optional[List[str]]]]:
    """
    逐人解析生效档位：每人取适用规则（人 ∈ 集合 ∧ 关键词命中 ∧ 时段内）的最小阈值；
    无命中回落全局默认阈值（rule_name 为 "默认"）。通知对象缺省为负责人本人。

    :param room_name: 群名（关键词匹配用）
    :type room_name: str
    :param bound_staff: 该群绑定负责人 wx 列表
    :type bound_staff: List[str]
    :param rules: 超时规则集
    :type rules: List[Dict[str, Any]]
    :param now: 当前时间（时段判定）
    :type now: datetime
    :param default_threshold: 全局默认阈值秒
    :type default_threshold: int
    :return: wx -> (阈值秒, 规则名, 通知对象 wx 列表或 None=本人)
    :rtype: Dict[str, Tuple[int, str, Optional[List[str]]]]
    """
    result: Dict[str, Tuple[int, str, Optional[List[str]]]] = {}
    for wx in bound_staff:
        best: Optional[Tuple[int, str, Optional[List[str]]]] = None
        keyword = ""
        for rule in rules:
            staff = rule.get("staff_wx_ids") or []
            if wx not in staff:
                continue
            kw = str(rule.get("room_keyword", "") or "")
            if kw and kw not in room_name:
                continue
            if not _in_schedule(rule, now):
                continue
            threshold = rule.get("threshold_seconds", default_threshold)
            if not isinstance(threshold, int) or isinstance(threshold, bool):
                continue
            if best is None or threshold < best[0]:
                notify = rule.get("notify_wx_ids")
                notify_to = notify if isinstance(notify, list) and notify else None
                best = (threshold, str(rule.get("name") or "规则"), notify_to)
            keyword = kw
        if best is None:
            result[wx] = (default_threshold, "默认", None)
        else:
            _ = keyword
            result[wx] = best
    return result


def is_whitelisted(content: str, custom_whitelist: Optional[List[Dict[str, Any]]]) -> bool:
    """
    结束语白名单判定：内容命中预置词库或自定义关键词（包含/完全匹配）即白名单。

    :param content: 消息内容（调用方 strip 后传入）
    :type content: str
    :param custom_whitelist: 自定义白名单 [{word, mode}]
    :type custom_whitelist: Optional[List[Dict[str, Any]]]
    :return: 是否命中白名单（不开回合）
    :rtype: bool
    """
    if content in PRESET_WHITELIST_WORDS:
        return True
    for entry in custom_whitelist or []:
        word = str(entry.get("word", "") or "").strip()
        if not word:
            continue
        if entry.get("mode") == WHITELIST_MODE_EXACT:
            if content == word:
                return True
        elif word in content:
            return True
    return False


def min_threshold_ms(
    tiers: Dict[str, Tuple[int, str, Optional[List[str]]]],
    default_threshold: int,
) -> int:
    """
    本轮扫描的最小阈值（毫秒）——scan Lua 的取回合窗口。

    :param tiers: resolve_tiers 结果（单群）
    :type tiers: Dict[str, Tuple[int, str, Optional[List[str]]]]
    :param default_threshold: 全局默认阈值秒
    :type default_threshold: int
    :return: 最小阈值毫秒
    :rtype: int
    """
    values = [t[0] for t in tiers.values()] or [default_threshold]
    return min(values) * 1000
