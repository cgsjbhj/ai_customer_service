#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_remind.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒路由与聚合推送 — 统一绑定解析路由接收人（单人→负责人, 多人/部门→全员），
#        按人聚合名下全部超时群为一条企微应用 markdown（推送失败不中断其余接收人）。

from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.wecom_app_client import get_wecom_client
from app.core.wecom_webhook_client import send_group_markdown
from app.repositories.room_binding import RoomBindingRepository
from app.services.reply_timeout_state import TimedOutTurn
from utils.logger_setup import logger

PushFunc = Callable[[List[str], str], Awaitable[Any]]


def ingest_grace_seconds(override: Optional[int] = None) -> int:
    """
    提醒判定的采集缓冲秒数：默认取一个聊天记录采集周期（CHAT_SYNC_INTERVAL_MINUTES）。

    回合状态由消费侧消息流驱动, 而增量采集存在周期延迟——阈值内已回复但尚未入库的回合
    会被扫描轮误判超时（2026-11-16 生产事件 1443）。判定口径推迟一个采集周期,
    保证「回复先于超时到达则不提醒」的 spec 场景在同步延迟内仍成立。

    :param override: 显式覆盖值（测试注入; None=取配置派生值）
    :type override: Optional[int]
    :return: 缓冲秒数（≥0）
    :rtype: int
    """
    if override is not None:
        return max(0, override)
    return max(0, settings.CHAT_SYNC_INTERVAL_MINUTES) * 60


def _rule_flag(rules: List[Dict[str, Any]], wx: str, rule_name: str) -> bool:
    """查规则是否开启推管理群标记。"""
    for rule in rules:
        if rule.get("name") == rule_name and wx in (rule.get("staff_wx_ids") or []):
            return bool(rule.get("push_admin_group", False))
    return False


async def _default_push(to_user: List[str], content: str) -> Any:
    """
    默认推送通道：企微自建应用 markdown。

    :param to_user: 接收人 wx_user_id 列表
    :type to_user: List[str]
    :param content: markdown 内容
    :type content: str
    :return: 结构化发送结果
    :rtype: Any
    """
    return await get_wecom_client().send_markdown(to_user=to_user, content=content)


def build_remind_content(rooms: List[Dict[str, Any]], now_ms: int) -> str:
    """
    构造单人聚合提醒 markdown（群名 + 已等待分钟 + 问题摘要；长度由推送客户端截断）。

    :param rooms: [{room_name, roomid, waited_seconds, excerpt}, ...]
    :type rooms: List[Dict[str, Any]]
    :param now_ms: 当前毫秒时间戳
    :type now_ms: int
    :return: markdown 文本
    :rtype: str
    """
    lines = ["**超时未回复提醒**"]
    for room in rooms:
        waited_min = max(1, (room["waited_seconds"] + 59) // 60)  # 分钟粒度统一向上取整
        name = room["room_name"] or room["roomid"]
        lines.append(f"- 【{name}】已等待 {waited_min} 分钟：{room['excerpt']}")
    return "\n".join(lines)


async def route_and_push(
    db: AsyncSession,
    turns: List[TimedOutTurn],
    now_ms: int,
    push: PushFunc = _default_push,
) -> Dict[str, Any]:
    """
    路由 + 聚合推送：解析绑定并集 → 按接收人聚合群 → 逐人一条推送。

    无绑定群跳过并计数（与报告未绑定群治理口径对齐）；单人推送失败记日志继续其余接收人。

    :param db: 数据库会话
    :type db: AsyncSession
    :param turns: 本轮超时回合（已被扫描原子标记）
    :type turns: List[TimedOutTurn]
    :param now_ms: 当前毫秒时间戳
    :type now_ms: int
    :param push: 推送函数（测试注入）
    :type push: PushFunc
    :return: {reminded_rooms, recipients, pushed, failed, unbound_rooms}
    :rtype: Dict[str, Any]
    """
    roomids = [t.roomid for t in turns]
    resolutions = await RoomBindingRepository(db).resolve_responders(roomids) if roomids else {}
    # 群名实时化（spec 6.1）：推送展示以 rooms 主数据当前值为准, 回合 hash 名仅兜底
    from app.models.room import Room as _Room

    _rows = (
        (await db.execute(select(_Room.roomid, _Room.room_name).where(_Room.roomid.in_(roomids)))).all()
        if roomids
        else []
    )
    fresh_names = {r[0]: (r[1] or "") for r in _rows}
    for turn in turns:
        fresh = fresh_names.get(turn.roomid)
        if fresh:
            turn.room_name = fresh
    rooms_by_user: Dict[str, List[Dict[str, Any]]] = {}
    unbound: List[str] = []
    for turn in turns:
        resolution = resolutions.get(turn.roomid)
        if resolution is None or not resolution.responder_wx_user_ids:
            unbound.append(turn.roomid)
            continue
        room_item = {
            "roomid": turn.roomid,
            "room_name": turn.room_name,
            "waited_seconds": max(0, (now_ms - turn.first_at) // 1000),
            "excerpt": turn.excerpt,
        }
        for wx_user_id in resolution.responder_wx_user_ids:
            rooms_by_user.setdefault(wx_user_id, []).append(room_item)

    pushed: Set[str] = set()
    failed: Set[str] = set()
    for wx_user_id, rooms in rooms_by_user.items():
        content = build_remind_content(rooms, now_ms)
        try:
            await push([wx_user_id], content)
            pushed.add(wx_user_id)
        except Exception as exc:  # noqa: BLE001  单接收人失败不中断本轮其余推送
            failed.add(wx_user_id)
            logger.bind(to_user=wx_user_id, rooms=len(rooms), error=str(exc)).warning(
                "超时提醒推送失败(不影响其余接收人)"
            )

    if unbound:
        logger.bind(unbound_rooms=unbound).info("超时回合命中未绑定群, 跳过提醒(治理口径与报告对齐)")
    return {
        "reminded_rooms": len(turns) - len(unbound),
        "recipients": len(rooms_by_user),
        "pushed": len(pushed),
        "failed": sorted(failed),
        "unbound_rooms": len(unbound),
    }


def build_remind_content_v2(rooms: List[Dict[str, Any]], rule_label: bool = True) -> str:
    """
    v2 文案：每群一行附命中规则名（分档可辨识）。

    :param rooms: [{room_name, roomid, waited_seconds, excerpt, rule_name?}, ...]
    :type rooms: List[Dict[str, Any]]
    :param rule_label: 是否附规则标签
    :type rule_label: bool
    :return: markdown 文本
    :rtype: str
    """
    lines = ["**超时未回复提醒**"]
    for room in rooms:
        waited_min = max(1, (room["waited_seconds"] + 59) // 60)  # 分钟粒度统一向上取整
        name = room["room_name"] or room["roomid"]
        rule = f"（{room['rule_name']}）" if rule_label and room.get("rule_name") else ""
        lines.append(f"- 【{name}】已等待 {waited_min} 分钟{rule}：{room['excerpt']}")
    return chr(10).join(lines)


async def route_and_push_v2(
    db: AsyncSession,
    turns: List[TimedOutTurn],
    now_ms: int,
    rules: List[Dict[str, Any]],
    default_threshold: int,
    push: PushFunc = _default_push,
    state: Optional[Any] = None,
    staff_name_by_wx: Optional[Dict[str, str]] = None,
    admin_config: Optional[Dict[str, Any]] = None,
    ingest_grace_s: Optional[int] = None,
) -> Dict[str, Any]:
    """
    v2 按人判档路由：对每回合 resolve_tiers → 到点（阈值+采集缓冲）且未提醒者推送 → ru 标记 → 全员完 rall
    → 事件落库（pending_reply）。按通知对象聚合（一人一条, 含多群）。

    :param db: 数据库会话
    :type db: AsyncSession
    :param turns: v2 扫描结果（含已提醒人列表）
    :type turns: List[TimedOutTurn]
    :param now_ms: 当前毫秒时间戳
    :type now_ms: int
    :param rules: 超时规则集
    :type rules: List[Dict[str, Any]]
    :param default_threshold: 全局默认阈值秒
    :type default_threshold: int
    :param push: 推送函数（测试注入）
    :type push: PushFunc
    :param state: 状态机（测试注入; None 则用 ReplyTimeoutStateV2）
    :type state: Optional[Any]
    :param staff_name_by_wx: wx → 姓名映射（事件快照用, 可空）
    :type staff_name_by_wx: Optional[Dict[str, str]]
    :param admin_config: 管理群 digest 配置（None=不发）
    :type admin_config: Optional[Dict[str, Any]]
    :param ingest_grace_s: 采集缓冲秒数覆盖（None=取 CHAT_SYNC_INTERVAL_MINUTES 派生）
    :type ingest_grace_s: Optional[int]
    :return: {turns, reminded, events_created, pushed, failed, unbound_rooms}
    :rtype: Dict[str, Any]
    """
    from datetime import datetime

    from app.models.reply_timeout_event import ReplyTimeoutEvent
    from app.services.reply_timeout_rules import BEIJING_TZ, resolve_duty, resolve_tiers

    if state is None:
        from app.services.reply_timeout_state import ReplyTimeoutStateV2

        state = ReplyTimeoutStateV2()
    grace_s = ingest_grace_seconds(ingest_grace_s)
    roomids = [t.roomid for t in turns]
    resolutions = await RoomBindingRepository(db).resolve_responders(roomids) if roomids else {}
    # 群名实时化（spec 6.1）：推送展示以 rooms 主数据当前值为准, 回合 hash 名仅兜底
    from app.models.room import Room as _Room

    _rows = (
        (await db.execute(select(_Room.roomid, _Room.room_name).where(_Room.roomid.in_(roomids)))).all()
        if roomids
        else []
    )
    fresh_names = {r[0]: (r[1] or "") for r in _rows}
    for turn in turns:
        fresh = fresh_names.get(turn.roomid)
        if fresh:
            turn.room_name = fresh
    rooms_by_notify: Dict[str, List[Dict[str, Any]]] = {}
    events: List[ReplyTimeoutEvent] = []
    reminded_pairs = 0
    unbound = 0
    now_dt = datetime.fromtimestamp(now_ms / 1000, tz=BEIJING_TZ)
    for turn in turns:
        resolution = resolutions.get(turn.roomid)
        if resolution is None or not resolution.responder_wx_user_ids:
            unbound += 1
            continue
        bound = sorted(resolution.responder_wx_user_ids)
        tiers = resolve_tiers(turn.room_name or turn.roomid, bound, rules, now_dt, default_threshold)
        all_done = True
        for wx in bound:
            threshold_s, rule_name, notify_to = tiers[wx]
            if wx in turn.reminded_wx:
                continue  # 该人已提醒过（本回合）
            waited_s = max(0, (now_ms - turn.first_at) // 1000)
            if waited_s < threshold_s + grace_s:
                all_done = False  # 该人未到点（含采集缓冲）, 回合仍需保留
                continue
            targets = notify_to or [wx]
            item = {
                "roomid": turn.roomid,
                "room_name": turn.room_name,
                "waited_seconds": waited_s,
                "excerpt": turn.excerpt,
                "rule_name": rule_name,
                "notify_for": [wx],
                "push_admin_group": bool((tiers.get(wx) and False) or _rule_flag(rules, wx, rule_name)),
            }
            for target in targets:
                rooms_by_notify.setdefault(target, []).append(item)
            for _target in targets:
                events.append(
                    ReplyTimeoutEvent(
                        roomid=turn.roomid,
                        room_name=turn.room_name,
                        first_msgid=f"{turn.first_at}",
                        first_at=turn.first_at,
                        excerpt=turn.excerpt,
                        staff_wx_id=wx,
                        staff_name=(staff_name_by_wx or {}).get(wx),
                        rule_name=rule_name,
                        threshold_seconds=threshold_s,
                        reminded_at=now_dt,
                        status="pending_reply",
                    )
                )
            await state.mark_person_reminded(turn.roomid, wx)
            reminded_pairs += 1
        # ── 值班规则路由（spec: reply-timeout-duty-rule）：提醒对象不受绑定并集约束 ──
        duty_tiers = resolve_duty(turn.room_name or turn.roomid, bound, rules, now_dt)
        for threshold_s, rule_name, duty_targets in duty_tiers:
            for wx in duty_targets:
                if wx in turn.reminded_wx:
                    continue  # 该值班对象本回合已提醒
                waited_s = max(0, (now_ms - turn.first_at) // 1000)
                if waited_s < threshold_s + grace_s:
                    all_done = False  # 值班对象未到点（含采集缓冲）, 回合仍需保留
                    continue
                item = {
                    "roomid": turn.roomid,
                    "room_name": turn.room_name,
                    "waited_seconds": waited_s,
                    "excerpt": turn.excerpt,
                    "rule_name": rule_name,
                    "notify_for": [wx],
                    "push_admin_group": False,
                }
                rooms_by_notify.setdefault(wx, []).append(item)
                events.append(
                    ReplyTimeoutEvent(
                        roomid=turn.roomid,
                        room_name=turn.room_name,
                        first_msgid=f"{turn.first_at}",
                        first_at=turn.first_at,
                        excerpt=turn.excerpt,
                        staff_wx_id=wx,
                        staff_name=(staff_name_by_wx or {}).get(wx),
                        rule_name=rule_name,
                        threshold_seconds=threshold_s,
                        reminded_at=now_dt,
                        status="pending_reply",
                    )
                )
                await state.mark_person_reminded(turn.roomid, wx)
                reminded_pairs += 1
        if all_done:
            await state.mark_all_reminded(turn.roomid)

    digest_items: List[Dict[str, Any]] = [
        r for rooms in rooms_by_notify.values() for r in rooms if r.get("push_admin_group")
    ]
    pushed: Set[str] = set()
    failed: List[str] = []
    for notify, rooms in rooms_by_notify.items():
        content = build_remind_content_v2(rooms)
        try:
            await push([notify], content)
            pushed.add(notify)
        except Exception as exc:  # noqa: BLE001  单接收人失败不中断
            failed.append(notify)
            logger.bind(to_user=notify, rooms=len(rooms), error=str(exc)).warning("超时提醒推送失败(不影响其余接收人)")
    for event in events:
        db.add(event)
    await db.flush()
    admin_digest_sent = False
    if admin_config is not None:
        admin_digest_sent = await push_admin_digest(admin_config, digest_items)
    return {
        "turns": len(turns),
        "reminded": reminded_pairs,
        "events_created": len(events),
        "pushed": len(pushed),
        "failed": sorted(failed),
        "unbound_rooms": unbound,
        "admin_digest_items": len(digest_items),
        "admin_digest_sent": admin_digest_sent,
    }


def build_admin_digest(items: List[Dict[str, Any]]) -> str:
    """
    管理群 digest 文案：本轮全部标记条目一行一条（群/负责人/等待/摘要/规则）。

    :param items: [{room_name, roomid, waited_seconds, excerpt, rule_name, notify_for}]
    :type items: List[Dict[str, Any]]
    :return: markdown 文本
    :rtype: str
    """
    lines = [f"**超时未回复（本轮 {len(items)} 条）**"]
    for item in items:
        waited_min = max(1, (item["waited_seconds"] + 59) // 60)  # 分钟粒度统一向上取整
        name = item["room_name"] or item["roomid"]
        who = "、".join(item.get("notify_for", []))
        lines.append(f"- 【{name}】{who} 已等待 {waited_min} 分钟（{item.get('rule_name', '')}）：{item['excerpt']}")
    return chr(10).join(lines)


async def push_admin_digest(
    admin_config: Dict[str, Any],
    digest_items: List[Dict[str, Any]],
) -> bool:
    """
    管理群同步推送：开关开+地址有效+有标记条目时发一条 digest；失败仅记日志（失败隔离）。

    :param admin_config: {enabled, webhook_url}
    :type admin_config: Dict[str, Any]
    :param digest_items: 标记条目（含 notify_for）
    :type digest_items: List[Dict[str, Any]]
    :return: 是否发送（含跳过=False）
    :rtype: bool
    """
    if not admin_config.get("enabled") or not admin_config.get("webhook_url"):
        return False
    if not digest_items:
        return False
    return await send_group_markdown(admin_config["webhook_url"], build_admin_digest(digest_items))
