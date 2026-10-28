#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_processor.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒消息处理器 — 增量事件消息按发送人分类驱动回合状态机：
#        客户侧(3/4)开/归入回合；机器人(1)或绑定并集内员工(2)闭合回合。
#        有效回复口径与报告配对算法同源（用户锁定：1机器人/2绑定员工均算）。

from typing import Any, Dict, List, Set

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.room_binding import RoomBindingRepository
from app.services.reply_timeout_state import ReplyTimeoutState

# sender_type 语义（fetcher 侧已标注）：1=机器人 2=员工 3=客户 4=未知（视同客户侧）
SENDER_ROBOT = 1
SENDER_STAFF = 2
SENDER_CUSTOMER = 3
SENDER_UNKNOWN = 4
_CUSTOMER_SIDE_TYPES = {SENDER_CUSTOMER, SENDER_UNKNOWN}


class ReplyTimeoutProcessor:
    """单事件处理器：一条增量事件 = 一个群的一批时序消息 → 状态机开/闭回合。"""

    def __init__(self, state: ReplyTimeoutState, db: AsyncSession) -> None:
        self.state = state
        self.db = db

    async def _resolve_responders(self, roomid: str) -> Set[str]:
        """
        解析该群绑定并集 wx_user_id 集合（无绑定返回空集, 无绑定群不产生提醒由扫描侧兜底）。

        :param roomid: 群 ID
        :type roomid: str
        :return: 绑定并集 wx_user_id 集合
        :rtype: Set[str]
        """
        resolution = (await RoomBindingRepository(self.db).resolve_responders([roomid])).get(roomid)
        if resolution is None:
            return set()
        return set(resolution.responder_wx_user_ids)

    async def process_event(self, event: Dict[str, Any]) -> Dict[str, int]:
        """
        按消息时间序驱动回合状态机，返回处理摘要（消费幂等由状态机 Lua 保证）。

        :param event: 增量事件载荷（collect_date/roomid/room_name/messages/last_seq）
        :type event: Dict[str, Any]
        :return: 摘要 {total, customer, valid_reply, ignored_staff, skipped}
        :rtype: Dict[str, int]
        """
        roomid: str = event["roomid"]
        room_name: str = event.get("room_name") or ""
        responders = await self._resolve_responders(roomid)
        messages: List[Dict[str, Any]] = sorted(
            (m for m in event.get("messages", []) if isinstance(m, dict) and m.get("msgid") and m.get("msgtime")),
            key=lambda m: m.get("msgtime", 0),
        )
        summary = {"total": len(messages), "customer": 0, "valid_reply": 0, "ignored_staff": 0, "skipped": 0}
        for msg in messages:
            sender_type = msg.get("sender_type", SENDER_UNKNOWN)
            from_user: str = msg.get("from_user") or ""
            if sender_type in _CUSTOMER_SIDE_TYPES:
                excerpt = str(msg.get("content") or "").strip() or f"[{msg.get('msgtype', 'msg')}]"
                await self.state.on_customer_message(
                    roomid=roomid,
                    turn_id=str(msg["msgid"]),
                    first_at=int(msg["msgtime"]),
                    excerpt=excerpt,
                    room_name=room_name,
                )
                summary["customer"] += 1
            elif sender_type == SENDER_ROBOT or (sender_type == SENDER_STAFF and from_user in responders):
                await self.state.on_valid_reply(roomid)
                summary["valid_reply"] += 1
            elif sender_type == SENDER_STAFF:
                summary["ignored_staff"] += 1
            else:
                summary["skipped"] += 1
        return summary
