#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_rt_20261119.py
# @Author: claude
# @Date: 2026/11/19
# @Desc: 一次性只读诊断 — 排查「川绵州鲜供应链 13 分钟却被提醒/统计 16 分钟」：
#        A) 该群 2026-11-19 全部超时事件（first_at/提醒/回复三时间轴 + 阈值）；
#        B) 控制中心 reply_timeout.* 配置实际值。

import asyncio
from datetime import datetime, timedelta, timezone

import asyncpg

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
DAY_START_MS = int(datetime(2026, 11, 19, 0, 0, 0, tzinfo=CST).timestamp() * 1000)


def ms_to_dt(v):
    if v is None:
        return "-"
    return datetime.fromtimestamp(v / 1000, tz=CST).strftime("%m-%d %H:%M:%S")


async def main():
    conn = await asyncpg.connect(DSN)
    try:
        rows = await conn.fetch(
            """
            SELECT id, roomid, room_name, first_at, reminded_at, replied_at, status,
                   threshold_seconds, rule_name, excerpt, staff_name
            FROM reply_timeout_events
            WHERE room_name LIKE '%川绵州鲜%' AND first_at >= $1
            ORDER BY first_at
            """,
            DAY_START_MS,
        )
        print(f"== A) 事件 {len(rows)} 条 ==")
        for r in rows:
            reminded_hms = r["reminded_at"].astimezone(CST).strftime("%H:%M:%S")
            replied_hms = r["replied_at"].astimezone(CST).strftime("%H:%M:%S") if r["replied_at"] else "-"
            print(
                f"#{r['id']} first_at={ms_to_dt(r['first_at'])} reminded={reminded_hms}"
                f" replied={replied_hms} status={r['status']}"
                f" threshold={r['threshold_seconds']}s rule={r['rule_name']} staff={r['staff_name']}"
                f" 摘要={r['excerpt']}"
            )
            gap_remind_ms = int(r["reminded_at"].timestamp() * 1000) - r["first_at"]
            ceil_min = (gap_remind_ms + 59999) // 60000
            print(f"    提醒耗时={gap_remind_ms / 1000:.0f}s(={gap_remind_ms / 60000:.1f}min, 向上取整分钟={ceil_min})")

        print("\n== B) reply_timeout 配置 ==")
        cfg = await conn.fetch(
            "SELECT key, value FROM system_configs WHERE key LIKE 'reply_timeout%' OR key LIKE '%timeout%'"
        )
        for c in cfg:
            print(f"{c['key']} = {c['value']}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
