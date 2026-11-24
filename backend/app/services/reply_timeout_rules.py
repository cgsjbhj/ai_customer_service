#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_rules.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时规则引擎 — 分人分档解析（spec: reply-timeout-reminder「超时判定」v2）：
#        规则 = {名称, 负责人集合, 阈值秒, 可选范围绑定(群名关键词多选 ∪ 群负责人多选),
#        可选生效时段, 可选通知对象}；
#        每人取适用规则最小阈值，无命中回落全局默认；含结束语白名单判定（纯函数）；
#        日报超时判定复用本引擎（配置独立存储, spec: chat-reply-timeout-metric「日报超时独立配置」）。

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

BEIJING_TZ = ZoneInfo("Asia/Shanghai")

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


def _beijing(now: datetime) -> datetime:
    """
    任意时区时间转北京时间（生效时段判定统一 Asia/Shanghai, 与部署时区无关）。

    :param now: 当前时间（任意时区）
    :type now: datetime
    :return: 北京时间
    :rtype: datetime
    """
    if now.tzinfo is None:
        now = now.astimezone()  # naive 视为本机时区
    return now.astimezone(BEIJING_TZ)


def _hhmm_to_minutes(text: str) -> Optional[int]:
    """
    HH:MM 转当日分钟数（非法格式返回 None, 由保存校验层拦截）。

    :param text: HH:MM 字符串
    :type text: str
    :return: 分钟数（0-1439）
    :rtype: Optional[int]
    """
    parts = text.split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def _in_schedule(rule: Dict[str, Any], now: datetime) -> bool:
    """
    判定当前是否在规则生效时段内（无 schedule 视为全天候）。

    时段 = 星期多选 + 起止 HH:MM（闭区间）；跨零点（起>止）时区间视为自起始日跨至次日，
    星期按窗口**起始日**归属（如 周一~周五 18:30-09:00 的周五窗口覆盖至周六 09:00）。
    判定一律按北京时间（spec: reply-timeout-duty-rule「生效时段判定」）。

    :param rule: 规则字典
    :type rule: Dict[str, Any]
    :param now: 当前时间（任意时区, 内部转北京）
    :type now: datetime
    :return: 是否生效
    :rtype: bool
    """
    schedule = rule.get("schedule")
    if not schedule:
        return True
    bj = _beijing(now)
    weekdays = schedule.get("weekdays")
    has_weekdays = isinstance(weekdays, list) and bool(weekdays)
    start = str(schedule.get("start", "") or "")
    end = str(schedule.get("end", "") or "")
    if not (start and end):
        return parse_weekday(bj) in weekdays if has_weekdays else True
    start_m = _hhmm_to_minutes(start)
    end_m = _hhmm_to_minutes(end)
    if start_m is None or end_m is None:
        return True  # 非法格式不在此拦截（保存校验整体拒绝）, 视为无时间区间
    minute = bj.hour * 60 + bj.minute
    today = parse_weekday(bj)
    if start_m <= end_m:
        in_window = start_m <= minute <= end_m
        return in_window and (today in weekdays) if has_weekdays else in_window
    # 跨零点：今日起始段（今日在星期集内且已到 start）或 昨日跨来的尾段（昨日为窗口起始日）
    if has_weekdays:
        if today in weekdays and minute >= start_m:
            return True
        yesterday = parse_weekday(bj - timedelta(days=1))
        return yesterday in weekdays and minute <= end_m
    return minute >= start_m or minute <= end_m


def _rule_keywords(rule: Dict[str, Any]) -> List[str]:
    """
    规则生效关键词集合：多选 room_keywords ∪ 旧单值 room_keyword（读兼容, spec: reply-timeout-rules）。

    :param rule: 规则字典
    :type rule: Dict[str, Any]
    :return: 去空去重（保序）后的关键词列表
    :rtype: List[str]
    """
    raw = rule.get("room_keywords")
    keywords = [str(k).strip() for k in raw if isinstance(k, str) and str(k).strip()] if isinstance(raw, list) else []
    legacy = str(rule.get("room_keyword", "") or "").strip()
    if legacy:
        keywords.append(legacy)
    return list(dict.fromkeys(keywords))


def _scope_hit(rule: Dict[str, Any], room_name: str, bound_staff: List[str]) -> bool:
    """
    规则范围命中（spec: reply-timeout-rules「范围命中判定」）：
    关键词命中（群名包含任一关键词）∪ 负责人命中（群绑定负责人含任一所选负责人）；
    两者均缺省/为空 = 全部群。负责人命中依赖群绑定关系, 未绑定群仅可关键词命中。

    :param rule: 规则字典
    :type rule: Dict[str, Any]
    :param room_name: 群名（关键词匹配用）
    :type room_name: str
    :param bound_staff: 该群绑定负责人 wx 列表
    :type bound_staff: List[str]
    :return: 是否命中
    :rtype: bool
    """
    keywords = _rule_keywords(rule)
    owners = rule.get("owner_wx_ids") or []
    if not keywords and not owners:
        return True
    if any(kw in room_name for kw in keywords):
        return True
    return any(wx in bound_staff for wx in owners)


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
        for rule in rules:
            if rule.get("type") == "duty":
                continue  # 值班规则不参与绑定人档位（spec: reply-timeout-duty-rule）
            staff = rule.get("staff_wx_ids") or []
            if wx not in staff:
                continue
            if not _scope_hit(rule, room_name, bound_staff):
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
        if best is None:
            result[wx] = (default_threshold, "默认", None)
        else:
            result[wx] = best
    return result


def resolve_report_threshold_seconds(
    room_name: str,
    bound_staff: List[str],
    rules: List[Dict[str, Any]],
    at: datetime,
    default_threshold: int,
    judge_wx_id: Optional[str],
) -> int:
    """
    日报超时判定生效阈值解析（spec: chat-reply-timeout-metric「日报超时独立配置」）。

    与超时提醒共用 ``resolve_tiers`` 档位语义（范围命中 ∪ 生效时段 ∪ 值班排除）——引擎共用、
    配置独立（传入的 rules/default_threshold 来自日报超时独立配置, 非提醒配置）：
    已回复事件按实际回复人档位判定；未回复事件（judge_wx_id=None）与异常未命中
    取绑定集合最小档；未绑定群（bound_staff 为空）回落全局默认阈值。
    生效时段按 ``at``（客户问题消息时间）锚定，北京时间判定。

    :param room_name: 群名（关键词匹配用）
    :type room_name: str
    :param bound_staff: 该群绑定负责人 wx 列表（空=未绑定群）
    :type bound_staff: List[str]
    :param rules: 超时规则集（与提醒同一份，值班规则内部排除）
    :type rules: List[Dict[str, Any]]
    :param at: 锚定时间（客户问题消息时间，任意时区，内部转北京）
    :type at: datetime
    :param default_threshold: 全局默认阈值秒（未命中回落值）
    :type default_threshold: int
    :param judge_wx_id: 判定人 wx（已回复=实际回复人取其档位；未回复=None 取最小档）
    :type judge_wx_id: Optional[str]
    :return: 该事件的生效阈值秒
    :rtype: int
    """
    if not bound_staff:
        return default_threshold
    tiers = resolve_tiers(room_name, bound_staff, rules, at, default_threshold)
    if judge_wx_id is not None and judge_wx_id in tiers:
        return tiers[judge_wx_id][0]
    return min(tier[0] for tier in tiers.values())


def resolve_duty(
    room_name: str,
    bound_staff: List[str],
    rules: List[Dict[str, Any]],
    now: datetime,
) -> List[Tuple[int, str, List[str]]]:
    """
    解析当前生效的值班规则列表（spec: reply-timeout-duty-rule「值班规则判定」）。

    值班规则（type=duty）按群独立于绑定人：范围命中（关键词多选 ∪ 群负责人多选,
    均留空=全部群, spec: reply-timeout-rules「范围命中判定」）且生效时段内
    的规则返回 (阈值秒, 规则名, 值班对象 wx 列表)；提醒对象不受群绑定并集约束。

    :param room_name: 群名（关键词匹配用）
    :type room_name: str
    :param bound_staff: 该群绑定负责人 wx 列表（负责人范围命中用）
    :type bound_staff: List[str]
    :param rules: 规则集
    :type rules: List[Dict[str, Any]]
    :param now: 当前时间（任意时区, 内部转北京）
    :type now: datetime
    :return: 生效值班规则 [(threshold_seconds, rule_name, notify_wx_ids), ...]
    :rtype: List[Tuple[int, str, List[str]]]
    """
    duty: List[Tuple[int, str, List[str]]] = []
    for rule in rules:
        if rule.get("type") != "duty":
            continue
        if not _scope_hit(rule, room_name, bound_staff):
            continue
        if not _in_schedule(rule, now):
            continue
        threshold = rule.get("threshold_seconds")
        if not isinstance(threshold, int) or isinstance(threshold, bool):
            continue
        notify = rule.get("notify_wx_ids")
        if not (isinstance(notify, list) and notify):
            continue
        duty.append((threshold, str(rule.get("name") or "值班规则"), [str(x) for x in notify]))
    return duty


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
