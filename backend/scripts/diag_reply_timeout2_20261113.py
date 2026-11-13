#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_reply_timeout2_20261113.py
# @Author: claude
# @Date: 2026/11/13
# @Desc: 一次性只读诊断(二) — 收窄断点：
#        1) resolve_responders SQL 复刻：活跃绑定群中有多少能解析出 ≥1 个 wx_user_id（H3 绑定解析落空）；
#        2) 近 14 天 sender_type=1(机器人) 消息分布 — 机器人回复由消费者 pod 驱动，可作 pod 存活性代理（H1）；
#        3) staff 表健康度（在职/有 wx_user_id 统计）。

import asyncio
import json
import sys
from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict

import asyncpg

DSN = "REDACTED_DSN"


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "300000"})
    try:
        # ── 1. 绑定解析复刻 ──────────────────────────────
        stats = await conn.fetchrow(
            """
            WITH bound_rooms AS (
                SELECT DISTINCT roomid FROM room_bindings WHERE is_deleted = 0
            ),
            staff_resolved AS (
                SELECT DISTINCT rb.roomid
                FROM room_bindings rb
                JOIN staffs s ON s.id = rb.target_id::int
                WHERE rb.is_deleted = 0 AND rb.target_type = 'staff'
                  AND s.is_active AND s.is_deleted = 0
                  AND COALESCE(s.wx_user_id, '') <> ''
            ),
            dept_resolved AS (
                SELECT DISTINCT rb.roomid
                FROM room_bindings rb
                JOIN staffs s ON s.department_id = rb.target_id::int
                WHERE rb.is_deleted = 0 AND rb.target_type = 'department'
                  AND s.is_active AND s.is_deleted = 0
                  AND COALESCE(s.wx_user_id, '') <> ''
            )
            SELECT
              (SELECT count(*) FROM bound_rooms) bound_rooms,
              (SELECT count(*) FROM (SELECT roomid FROM staff_resolved
                                     UNION SELECT roomid FROM dept_resolved) t) resolvable_rooms
            """
        )
        print(f"== 1. 绑定解析复刻: 活跃绑定群 {stats['bound_rooms']}, 可解析出回复人的群 {stats['resolvable_rooms']}")
        by_type = await conn.fetch(
            """
            SELECT rb.target_type,
                   count(*) rows_total,
                   count(*) FILTER (WHERE s.id IS NOT NULL AND COALESCE(s.wx_user_id,'') <> '') rows_resolved
            FROM room_bindings rb
            LEFT JOIN staffs s ON rb.target_type = 'staff' AND s.id = rb.target_id::int
            WHERE rb.is_deleted = 0
            GROUP BY 1
            """
        )
        for r in by_type:
            print(f"   {r['target_type']}: {r['rows_total']} 行, 解析成功 {r['rows_resolved']} 行")

        # ── 2. 机器人消息 14 天分布 ──────────────────────
        print("\n== 2. 近 14 天 sender_type 分布（消费者 pod 存活性代理）")
        for back in range(14):
            d = date(2026, 11, 13) - timedelta(days=back)
            counts: Counter = Counter()
            last_robot_ms = 0
            async with conn.transaction():
                cur = conn.cursor("SELECT messages_json FROM chat_record_days WHERE collect_date = $1", d)
                async for row in cur:
                    raw = row["messages_json"]
                    if isinstance(raw, str):
                        raw = json.loads(raw)
                    for m in raw or []:
                        if isinstance(m, dict) and m.get("msgid") and m.get("msgtime"):
                            st = m.get("sender_type", 4)
                            counts[st] += 1
                            if st == 1 and int(m["msgtime"]) > last_robot_ms:
                                last_robot_ms = int(m["msgtime"])
            robot = counts.get(1, 0)
            flag = "  ← 机器人零回复" if robot == 0 else ""
            print(
                f"   {d}: 1机器人={robot} 2员工={counts.get(2, 0)} "
                f"3客户={counts.get(3, 0)} 4未知={counts.get(4, 0)}{flag}"
            )

        # ── 3. staff 表健康度 ────────────────────────────
        s_stats = await conn.fetchrow(
            """
            SELECT count(*) total,
                   count(*) FILTER (WHERE is_active AND is_deleted = 0) active,
                   count(*) FILTER (WHERE is_active AND is_deleted = 0
                                      AND COALESCE(wx_user_id,'') <> '') active_with_wx
            FROM staffs
            """
        )
        print(
            f"\n== 3. staff 表: 总 {s_stats['total']}, 在职未删 {s_stats['active']}, 在职且有 wx_user_id {s_stats['active_with_wx']}"
        )
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
