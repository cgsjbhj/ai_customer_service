#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: minutes_source.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 纪要来源适配层 — spec: report-minutes「纪要来源与识别口径」。
#        来源契约：按报告窗口产出规范化原始条目（RawMinutesEntry），条目携带 source 标识；
#        首版仅 wecom_group（群聊标记消息），后续平台数据源（如 CRM 外勤）实现同契约即可接入。

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Set, Tuple

from app.services.minutes_parser import MINUTES_TYPE_IMPLEMENTATION, MINUTES_TYPE_VISIT, detect_minutes

MINUTES_SOURCE_WECOM_GROUP = "wecom_group"

# 东八区（msgtime 毫秒时间戳 → 本地日期，供"同人同日同内容"去重）
_CST = timezone(timedelta(hours=8))

# 群聊消息 sender_type（与采集端一致）：2=员工
_SENDER_TYPE_STAFF = 2


@dataclass
class RawMinutesEntry:
    """
    规范化纪要原始条目（来源无关）。

    :ivar msgid: 来源消息唯一 ID（点评批处理与去重的关联键）
    :ivar minutes_type: implementation / visit
    :ivar body: 剥离标记后的正文
    :ivar sender_wx: 发送人企微 userid
    :ivar sender_name: 消息携带的发送人名（兜底用）
    :ivar roomid: 来源群 ID
    :ivar room_name: 来源群名
    :ivar msgtime: 消息毫秒时间戳
    :ivar source: 来源标识（wecom_group / 未来 crm_checkin 等）
    :ivar dedup: 同人同日同内容重复提交已合并
    """

    msgid: str
    minutes_type: str
    body: str
    sender_wx: str
    sender_name: str
    roomid: str
    room_name: str
    msgtime: int
    source: str = MINUTES_SOURCE_WECOM_GROUP
    dedup: bool = field(default=False)


def collect_wecom_group_minutes(
    groups: List[Tuple[str, str, List[Dict[str, Any]]]],
    member_wx_set: Set[str],
) -> List[RawMinutesEntry]:
    """
    群聊来源适配器：扫描窗口内全部群消息，识别实施组成员发送的标记纪要。

    识别口径（spec）：任意群、sender_type=员工、正文行首标记（宽容变体）；
    发送人须在实施组成员并集内；同人同日同内容（同类型同正文）合并计 1 条并标 dedup。

    :param groups: [(roomid, room_name, messages)]（报告已加载的窗口内群消息）
    :param member_wx_set: 实施组成员 wx_user_id 并集（空集直接返回空列表）
    :return: 规范化条目列表（按 msgtime 升序）
    :rtype: List[RawMinutesEntry]
    """
    if not member_wx_set:
        return []
    entries: List[RawMinutesEntry] = []
    for roomid, room_name, messages in groups:
        for msg in messages:
            if int(msg.get("sender_type") or 0) != _SENDER_TYPE_STAFF:
                continue
            sender_wx = str(msg.get("from_user") or "")
            if sender_wx not in member_wx_set:
                continue
            detected = detect_minutes(str(msg.get("content") or ""))
            if detected is None:
                continue
            minutes_type, body = detected
            entries.append(
                RawMinutesEntry(
                    msgid=str(msg.get("msgid") or ""),
                    minutes_type=minutes_type,
                    body=body,
                    sender_wx=sender_wx,
                    sender_name=str(msg.get("from_user_name") or ""),
                    roomid=roomid,
                    room_name=room_name or "",
                    msgtime=int(msg.get("msgtime") or 0),
                )
            )
    entries.sort(key=lambda e: (e.msgtime, e.msgid))
    # 同人同日同类型同正文去重（日期取 msgtime 东八区日；跨月窗口不同日不算重复）：保留最早一条并标注
    seen: Set[Tuple[str, str, str, str]] = set()
    deduped: List[RawMinutesEntry] = []
    for entry in entries:
        local_date = datetime.fromtimestamp(entry.msgtime / 1000, tz=_CST).strftime("%Y-%m-%d")
        key = (entry.sender_wx, local_date, entry.minutes_type, entry.body)
        if key in seen:
            for kept in deduped:
                if (kept.sender_wx, kept.minutes_type, kept.body) == (
                    entry.sender_wx,
                    entry.minutes_type,
                    entry.body,
                ) and datetime.fromtimestamp(kept.msgtime / 1000, tz=_CST).strftime("%Y-%m-%d") == local_date:
                    kept.dedup = True
                    break
            continue
        seen.add(key)
        deduped.append(entry)
    return deduped


MINUTES_TYPE_LABELS = {
    MINUTES_TYPE_IMPLEMENTATION: "实施纪要",
    MINUTES_TYPE_VISIT: "回访纪要",
}
