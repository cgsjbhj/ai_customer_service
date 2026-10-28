#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_remind.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒路由与聚合推送 — 统一绑定解析路由接收人（单人→负责人, 多人/部门→全员），
#        按人聚合名下全部超时群为一条企微应用 markdown（推送失败不中断其余接收人）。

from typing import Any, Awaitable, Callable, Dict, List, Set

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.wecom_app_client import get_wecom_client
from app.repositories.room_binding import RoomBindingRepository
from app.services.reply_timeout_state import TimedOutTurn
from utils.logger_setup import logger

PushFunc = Callable[[List[str], str], Awaitable[Any]]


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
        waited_min = max(1, room["waited_seconds"] // 60)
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
