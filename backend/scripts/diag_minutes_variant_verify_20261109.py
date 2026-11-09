#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_minutes_variant_verify_20261109.py
# @Author: AI
# @Date: 2026/11/9
# @Desc: 一次性诊断脚本（只读）— fix-minutes-marker-variants 任务 2.1：
#        用放宽后的本地 detect_minutes 跑生产近几日真实「纪要」消息，
#        验证此前漏抓形态（无括号/# #空格）全部命中、已命中形态零回归。

import asyncio
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import asyncpg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.minutes_parser import detect_minutes  # noqa: E402

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
START_DATE = date(2026, 11, 4)
END_DATE = date(2026, 11, 9)


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "60000"})
    try:
        records = await conn.fetch(
            """
            SELECT cr.roomid, cr.room_name, cr.collect_date, cr.messages_json
            FROM chat_record_days cr
            JOIN collection_tracker ct ON ct.collect_date = cr.collect_date
            WHERE cr.collect_date BETWEEN $1 AND $2
              AND cr.is_deleted = 0 AND ct.status = 'success' AND ct.is_deleted = 0
            """,
            START_DATE,
            END_DATE,
        )
        total = hit = miss = 0
        miss_lines = []
        for rec in records:
            msgs = rec["messages_json"]
            if isinstance(msgs, str):
                msgs = json.loads(msgs) if msgs else []
            for msg in msgs:
                content = str(msg.get("content") or "")
                if "纪要" not in content:
                    continue
                total += 1
                detected = detect_minutes(content)
                if detected is None:
                    miss += 1
                    miss_lines.append(
                        f"  [{datetime.fromtimestamp(int(msg.get('msgtime') or 0) / 1000, tz=CST).strftime('%m-%d %H:%M')}]"
                        f" {msg.get('from_user_name')} @ {rec['room_name'] or rec['roomid']}: {content[:60]!r}"
                    )
                else:
                    hit += 1
        print(f"含「纪要」消息共 {total} 条：命中 {hit}，未命中 {miss}")
        if miss_lines:
            print("未命中明细（应仅为标记不在行首等口径外消息）：")
            print("\n".join(miss_lines))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
