#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_incremental_consumer.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 聊天增量消息消费者 — 校验事件契约并将消息分类驱动超时提醒回合状态机
#        （spec: chat-incremental-stream「占位消费者行为」已升级为实装, 契约与幂等保留;
#        采集侧零改动, 状态机幂等由 reply_timeout_turn.lua 保证）。

import json
from typing import Any, ClassVar, Dict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.room import Room
from app.services.binding_sync import BindingSyncService
from app.services.reply_timeout_processor import ReplyTimeoutProcessor
from app.services.reply_timeout_state import ReplyTimeoutState
from app.services.system_config_service import SystemConfigService
from consumer.base_consumer import BaseConsumer
from consumer.queue_names import CHAT_INCREMENTAL_QUEUE
from utils.logger_setup import logger


class ChatIncrementalConsumer(BaseConsumer):
    """聊天增量消息消费者：契约校验 → 消息分类 → 回合状态机开/闭。"""

    queue_name: ClassVar[str] = CHAT_INCREMENTAL_QUEUE
    max_workers: ClassVar[int] = 2

    def unpack_message(self, raw_message: bytes) -> Dict[str, Any]:
        """
        解包并校验聊天增量事件 JSON 契约 (collect_date + roomid + messages + last_seq)

        :param raw_message: JSON 编码的原始事件字节
        :type raw_message: bytes
        :return: 聊天增量事件字典
        :rtype: Dict[str, Any]
        :raises ValueError: 当事件不符合契约时（BaseConsumer 按永久失败 DROP）
        """
        payload = json.loads(raw_message)
        if not isinstance(payload, dict):
            raise ValueError("聊天增量事件必须是 JSON 对象")

        collect_date = payload.get("collect_date")
        if not isinstance(collect_date, str) or not collect_date:
            raise ValueError("聊天增量事件缺少有效 collect_date")

        roomid = payload.get("roomid")
        if not isinstance(roomid, str) or not roomid:
            raise ValueError("聊天增量事件缺少有效 roomid")

        messages = payload.get("messages")
        if not isinstance(messages, list):
            raise ValueError("聊天增量事件缺少有效 messages")

        last_seq = payload.get("last_seq")
        if isinstance(last_seq, bool) or not isinstance(last_seq, int) or last_seq < 0:
            raise ValueError("聊天增量事件缺少有效 last_seq")
        payload["last_seq"] = last_seq
        return payload

    async def _build_processor(self, db: AsyncSession) -> ReplyTimeoutProcessor:
        """
        构造回合处理器（测试注入点）。

        :param db: 数据库会话
        :type db: AsyncSession
        :return: 处理器实例
        :rtype: ReplyTimeoutProcessor
        """
        _, whitelist = await SystemConfigService(db).get_timeout_rules()
        return ReplyTimeoutProcessor(state=ReplyTimeoutState(), db=db, custom_whitelist=whitelist)

    async def process_message(self, payload: Any) -> None:
        """
        处理增量事件: ① 消息按发送人分类驱动回合状态机（客户侧开回合, 机器人/绑定员工闭合）；
        ② 群名回流（事件名 ≠ rooms 主数据即更新, 分钟级保真）并触发绑定跟随检查（spec: binding-sync）。
        同一事件重复投递由状态机 Lua 幂等吸收（at-least-once）；回流属次要语义, 失败记日志不影响主链路。

        :param payload: 聊天增量事件字典
        :type payload: Any
        :return: None
        :rtype: None
        """
        event: Dict[str, Any] = payload
        async with AsyncSessionLocal() as db:
            processor = await self._build_processor(db)
            summary = await processor.process_event(event)
            await self._backflow_room_name(db, event)
            await db.commit()
        logger.bind(
            roomid=event["roomid"],
            room_name=event.get("room_name") or "",
            collect_date=event["collect_date"],
            message_count=len(event["messages"]),
            last_seq=event["last_seq"],
            **summary,
        ).info("聊天增量事件已消费(超时回合)")

    async def _backflow_room_name(self, db: AsyncSession, event: Dict[str, Any]) -> None:
        """
        群名回流：事件携带群名与 rooms 主数据不同则更新，并触发绑定跟随检查（改名=交接信号）。
        群未注册到 rooms 时跳过（注册归采集侧）；失败记日志不中断消费。

        :param db: 数据库会话
        :type db: AsyncSession
        :param event: 聊天增量事件字典
        :type event: Dict[str, Any]
        :return: None
        :rtype: None
        """
        room_name = str(event.get("room_name") or "").strip()
        if not room_name:
            return
        try:
            row = (await db.execute(select(Room).where(Room.roomid == event["roomid"]))).scalars().first()
            if row is None or (row.room_name or "") == room_name:
                return
            old_name = row.room_name or ""
            row.room_name = room_name
            await BindingSyncService(db).check_room(event["roomid"], old_name, room_name)
            logger.bind(roomid=event["roomid"], old_name=old_name, new_name=room_name).info("群名回流(改名)")
        except Exception:  # noqa: BLE001  次要语义隔离: 回流失败不影响回合状态消费
            await db.rollback()
            logger.exception("群名回流失败(不影响消费): roomid={}", event["roomid"])
