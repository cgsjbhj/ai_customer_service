#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: seed_chat_image_e2e.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: E2E 测试预置数据 — 幂等插入含图 chat_record_days, 供前端 chat-record-image E2E 验证图片渲染

"""
E2E 图片渲染测试数据 seed 脚本

在 chat_record_days 表中幂等插入一条"昨天 + e2e-img-room"的群聊记录,
messages_json 包含 1 条 image 消息 + 1 条 text 消息, 供前端
chat-record-image.spec.ts 验证聊天记录图片渲染 (前端 onMounted 默认选昨天)。

- 无参数: 按 (collect_date, roomid) 幂等 upsert, 存在则 UPDATE 消息内容, 不存在则 INSERT
- --clean: 删除该测试行

使用方式:
    .. code-block:: bash

        cd backend
        APP_ENV=development .venv/bin/python3 scripts/seed_chat_image_e2e.py
        APP_ENV=development .venv/bin/python3 scripts/seed_chat_image_e2e.py --clean
"""

import asyncio
import os
import sys
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

# 确保 APP_ENV 已设置 (默认 development, 与 seed_e2e_wecom_user.py 对齐)
if "APP_ENV" not in os.environ:
    os.environ["APP_ENV"] = "development"

# 将 backend 根目录加入 sys.path, 使 from app 导入生效
_backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_root not in sys.path:
    sys.path.insert(0, _backend_root)

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.chat_record import ChatRecordDay  # noqa: E402

# E2E 测试专用群标识 (前端 spec 固定读取该 roomid)
_ROOM_ID: str = "e2e-img-room"
_ROOM_NAME: str = "E2E图片群"
# 前端 chat-record-image E2E 期望的图片直链 (Vite dev server 静态资源)
_IMAGE_URL: str = "http://localhost:5173/e2e-test-image.svg"


def _build_messages() -> List[Dict[str, Any]]:
    """
    构造 E2E 测试消息数组 (1 条 image + 1 条 text)

    两条消息使用同一当前毫秒时间戳, 模拟同一时刻采集的会话消息;
    image 消息带 image_url 供前端渲染, text 消息带 content 供文本断言。

    :return: messages_json 消息数组
    :rtype: List[Dict[str, Any]]
    """
    now_ms: int = int(time.time() * 1000)
    return [
        {
            "msgid": "e2e-img-1",
            "from_user": "u1",
            "from_user_name": "测试员",
            "msgtype": "image",
            "image_url": _IMAGE_URL,
            "file_record_id": None,
            "msgtime": now_ms,
            "sender_type": 2,
            "content": None,
        },
        {
            "msgid": "e2e-txt-1",
            "from_user": "u1",
            "from_user_name": "测试员",
            "msgtype": "text",
            "content": "E2E文本消息",
            "image_url": None,
            "file_record_id": None,
            "msgtime": now_ms,
            "sender_type": 2,
        },
    ]


async def seed() -> None:
    """
    幂等 upsert 一条含图 chat_record_days (昨天 + e2e-img-room)

    先按 (collect_date, roomid) 查询, 已存在则更新 messages_json / message_count,
    不存在则新建插入; is_deleted 保持 0。操作完成打印目标 collect_date 便于核对。

    :return: None
    :rtype: None
    """
    target_date: date = date.today() - timedelta(days=1)
    messages: List[Dict[str, Any]] = _build_messages()

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ChatRecordDay).where(
                ChatRecordDay.collect_date == target_date,
                ChatRecordDay.roomid == _ROOM_ID,
            )
        )
        record: Optional[ChatRecordDay] = result.scalars().first()

        if record is None:
            record = ChatRecordDay(
                collect_date=target_date,
                roomid=_ROOM_ID,
                room_name=_ROOM_NAME,
                message_count=len(messages),
                messages_json=messages,
                is_deleted=0,
            )
            session.add(record)
            await session.commit()
            print(f"已插入 E2E 图片群聊记录: collect_date={target_date}, roomid={_ROOM_ID}")
        else:
            record.messages_json = messages
            record.message_count = len(messages)
            record.is_deleted = 0
            await session.commit()
            print(f"已更新 E2E 图片群聊记录: collect_date={target_date}, roomid={_ROOM_ID}")

        print(f"消息数={len(messages)}, 图片消息={_IMAGE_URL}")


async def clean() -> None:
    """
    删除 E2E 测试行 (昨天 + e2e-img-room)

    E2E 测试数据为临时预置, clean 物理删除该行, 保证可重复 seed / 不残留脏数据。

    :return: None
    :rtype: None
    """
    target_date: date = date.today() - timedelta(days=1)

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ChatRecordDay).where(
                ChatRecordDay.collect_date == target_date,
                ChatRecordDay.roomid == _ROOM_ID,
            )
        )
        record: Optional[ChatRecordDay] = result.scalars().first()

        if record is None:
            print(f"未找到 E2E 图片群聊记录, 无需清理: collect_date={target_date}, roomid={_ROOM_ID}")
            return

        await session.delete(record)
        await session.commit()
        print(f"已删除 E2E 图片群聊记录: id={record.id}, collect_date={target_date}, roomid={_ROOM_ID}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--clean":
        asyncio.run(clean())
    else:
        asyncio.run(seed())
