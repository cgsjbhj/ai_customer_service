#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_incremental_consumer.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 聊天增量消息占位消费者 — 校验事件契约并输出结构化日志, 打通「采集 → 事件流 → 消费」链路。
#        不写任何业务数据; 后续超时提醒等处理器在本消费者内扩展, 采集侧零改动。

import json
from typing import Any, ClassVar, Dict

from consumer.base_consumer import BaseConsumer
from consumer.queue_names import CHAT_INCREMENTAL_QUEUE
from utils.logger_setup import logger


class ChatIncrementalConsumer(BaseConsumer):
    """聊天增量消息占位消费者: 校验载荷 + 结构化日志摘要, 无业务写入。"""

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

    async def process_message(self, payload: Any) -> None:
        """
        占位处理: 输出结构化日志摘要(群/日期/条数/游标), 不修改任何业务数据。

        同一事件重复投递仅重复输出日志（幂等），满足 at-least-once 语义。

        :param payload: 聊天增量事件字典
        :type payload: Any
        :return: None
        :rtype: None
        """
        event: Dict[str, Any] = payload
        logger.bind(
            roomid=event["roomid"],
            room_name=event.get("room_name") or "",
            collect_date=event["collect_date"],
            message_count=len(event["messages"]),
            last_seq=event["last_seq"],
        ).info("聊天增量事件已消费(占位)")
