#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_processor.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒消息处理器 — 增量事件消息按发送人分类驱动回合状态机：
#        客户侧(3/4)开/归入回合；机器人(1)或任一员工(2)闭合回合（spec: timeout-any-staff-reply）。
#        闭合后按回复人分流记录处理：绑定人/机器人回复 → 超时记录回填已回复；
#        非绑定员工（替回）→ 移除该回合超时记录（已推送消息无法撤回，仅记录侧移除）。

from typing import Any, Dict, List, Optional, Set

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.room_binding import RoomBindingRepository
from app.services.reply_timeout_rules import is_whitelisted
from app.services.reply_timeout_state import ReplyTimeoutState, is_placeholder_excerpt

# sender_type 语义（fetcher 侧已标注）：1=机器人 2=员工 3=客户 4=未知（视同客户侧）
SENDER_ROBOT = 1
SENDER_STAFF = 2
SENDER_CUSTOMER = 3
SENDER_UNKNOWN = 4
_CUSTOMER_SIDE_TYPES = {SENDER_CUSTOMER, SENDER_UNKNOWN}


class ReplyTimeoutProcessor:
    """单事件处理器：一条增量事件 = 一个群的一批时序消息 → 状态机开/闭回合。"""

    def __init__(
        self,
        state: ReplyTimeoutState,
        db: AsyncSession,
        custom_whitelist: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.state = state
        self.db = db
        self.custom_whitelist = custom_whitelist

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
        :return: 摘要 {total, customer, valid_reply, substitute_reply, skipped}
        :rtype: Dict[str, int]
        """
        roomid: str = event["roomid"]
        room_name: str = event.get("room_name") or ""
        responders = await self._resolve_responders(roomid)
        messages: List[Dict[str, Any]] = sorted(
            (m for m in event.get("messages", []) if isinstance(m, dict) and m.get("msgid") and m.get("msgtime")),
            key=lambda m: m.get("msgtime", 0),
        )
        summary = {"total": len(messages), "customer": 0, "valid_reply": 0, "substitute_reply": 0, "skipped": 0}
        for msg in messages:
            sender_type = msg.get("sender_type", SENDER_UNKNOWN)
            from_user: str = msg.get("from_user") or ""
            if sender_type in _CUSTOMER_SIDE_TYPES:
                content = str(msg.get("content") or "").strip()
                if is_whitelisted(content, self.custom_whitelist):
                    summary["skipped"] += 1
                    continue  # 结束语白名单: 不开回合（spec: reply-timeout-rules）
                msgtype = str(msg.get("msgtype") or "")
                excerpt = content or f"[{msgtype or 'msg'}]"
                await self.state.on_customer_message(
                    roomid=roomid,
                    turn_id=str(msg["msgid"]),
                    first_at=int(msg["msgtime"]),
                    excerpt=excerpt,
                    room_name=room_name,
                    is_placeholder=is_placeholder_excerpt(content, msgtype),
                )
                summary["customer"] += 1
            elif sender_type in (SENDER_ROBOT, SENDER_STAFF):
                # 任一我方侧回复均闭合回合（机器人或任一员工，不再要求绑定并集内）
                is_substitute = sender_type == SENDER_STAFF and from_user not in responders
                closed = await self.state.on_valid_reply(roomid)
                if closed:
                    if is_substitute:
                        # 替回闭合：移除该回合已落的超时记录，而非回填已回复
                        await self._remove_pending_events(roomid)
                    else:
                        await self._mark_events_replied(roomid, int(msg["msgtime"]))
                summary["valid_reply"] += 1
                if is_substitute:
                    summary["substitute_reply"] += 1
            else:
                summary["skipped"] += 1
        return summary

    async def _mark_events_replied(self, roomid: str, replied_at_ms: int) -> None:
        """
        回合被有效回复闭合：该群 pending_reply 事件回填 replied + 回复时间。

        :param roomid: 群 ID
        :type roomid: str
        :param replied_at_ms: 回复消息毫秒时间戳
        :type replied_at_ms: int
        :return: None
        :rtype: None
        """
        from datetime import datetime, timezone

        from sqlalchemy import update

        from app.models.reply_timeout_event import ReplyTimeoutEvent

        await self.db.execute(
            update(ReplyTimeoutEvent)
            .where(
                ReplyTimeoutEvent.roomid == roomid,
                ReplyTimeoutEvent.status == "pending_reply",
                ReplyTimeoutEvent.is_deleted == 0,
            )
            .values(status="replied", replied_at=datetime.fromtimestamp(replied_at_ms / 1000, tz=timezone.utc))
        )

    async def _remove_pending_events(self, roomid: str) -> None:
        """
        替回闭合：逻辑删除该群全部待回复超时记录（spec: timeout-any-staff-reply——
        替回回合不提醒、记录移除；已推送的提醒消息无法撤回，仅记录侧移除）。

        :param roomid: 群 ID
        :type roomid: str
        :return: None
        :rtype: None
        """
        from sqlalchemy import update

        from app.models.reply_timeout_event import ReplyTimeoutEvent

        await self.db.execute(
            update(ReplyTimeoutEvent)
            .where(
                ReplyTimeoutEvent.roomid == roomid,
                ReplyTimeoutEvent.status == "pending_reply",
                ReplyTimeoutEvent.is_deleted == 0,
            )
            .values(is_deleted=1)
        )
