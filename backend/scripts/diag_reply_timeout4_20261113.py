#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_reply_timeout4_20261113.py
# @Author: claude
# @Date: 2026/11/13
# @Desc: 一次性只读诊断(四) — 修复部署后验证推送覆盖：
#        1) reply_timeout_events 现状（总量/日分布/按人）；2) 周玟：账号/绑定群/是否命中事件；
#        3) 新架构 群：绑定覆盖率与事件命中；4) 周玟名下群近 2 日 would-be 超时候选。

import asyncio
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple

import asyncpg

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
PRESET_WHITELIST_WORDS = {
    "好的",
    "好滴",
    "好呢",
    "嗯",
    "嗯嗯",
    "哦",
    "OK",
    "ok",
    "okay",
    "可以",
    "收到",
    "谢谢",
    "感谢",
    "明白了",
    "了解了",
    "辛苦了",
}


def load(raw: Any) -> List[Any]:
    if isinstance(raw, str):
        return json.loads(raw) or []
    return raw or []


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "300000"})
    try:
        # ── 1. 事件现状 ──────────────────────────────────
        tot = await conn.fetchval("SELECT count(*) FROM reply_timeout_events WHERE is_deleted = 0")
        print(f"== 1. reply_timeout_events 未删总数: {tot}")
        daily = await conn.fetch(
            "SELECT reminded_at::date d, count(*) c FROM reply_timeout_events "
            "WHERE is_deleted = 0 GROUP BY 1 ORDER BY 1 DESC LIMIT 7"
        )
        for r in daily:
            print(f"   {r['d']}: {r['c']} 条")
        by_staff = await conn.fetch(
            "SELECT staff_wx_id, staff_name, count(*) c FROM reply_timeout_events "
            "WHERE is_deleted = 0 GROUP BY 1,2 ORDER BY 3 DESC LIMIT 15"
        )
        print("   按被提醒人 TOP15:")
        for r in by_staff:
            print(f"     {r['staff_wx_id']} ({r['staff_name'] or '?'}): {r['c']} 条")
        recent = await conn.fetch(
            "SELECT room_name, staff_wx_id, staff_name, rule_name, threshold_seconds, "
            "to_char(reminded_at AT TIME ZONE 'Asia/Shanghai', 'MM-DD HH24:MI') t, status "
            "FROM reply_timeout_events WHERE is_deleted = 0 ORDER BY reminded_at DESC LIMIT 8"
        )
        print("   最新 8 条:")
        for r in recent:
            print(
                f"     [{r['t']}] {r['room_name']} → {r['staff_name'] or r['staff_wx_id']} ({r['rule_name']}/{r['threshold_seconds']}s) {r['status']}"
            )

        # ── 2. 周玟 ──────────────────────────────────────
        staff = await conn.fetchrow(
            "SELECT id, wx_user_id, name, is_active, is_deleted FROM staffs WHERE name = '周玟'"
        )
        print(f"\n== 2. 周玟: {dict(staff) if staff else 'staffs 表无此人'}")
        zhou_wx = ""
        if staff:
            zhou_wx = staff["wx_user_id"]
            rooms = await conn.fetch(
                "SELECT r.roomid, r.room_name FROM room_bindings rb "
                "JOIN rooms r ON r.roomid = rb.roomid "
                "WHERE rb.is_deleted = 0 AND rb.target_type = 'staff' AND rb.target_id = $1 "
                "ORDER BY r.room_name",
                staff["id"],
            )
            print(
                f"   绑定群 {len(rooms)} 个; 名含「新架构」: {sum(1 for x in rooms if x['room_name'] and '新架构' in x['room_name'])}"
            )
            for x in rooms[:10]:
                print(f"     {x['room_name']}")
            ev = await conn.fetchval(
                "SELECT count(*) FROM reply_timeout_events WHERE is_deleted = 0 AND staff_wx_id = $1",
                zhou_wx,
            )
            print(f"   命中提醒事件: {ev} 条")

        # ── 3. 新架构 群 ────────────────────────────────
        all_rooms = await conn.fetch(
            "SELECT r.roomid, r.room_name, "
            "EXISTS(SELECT 1 FROM room_bindings rb WHERE rb.roomid = r.roomid AND rb.is_deleted = 0) bound "
            "FROM rooms r WHERE r.room_name LIKE '%新架构%' AND r.is_deleted = 0"
        )
        bound_cnt = sum(1 for x in all_rooms if x["bound"])
        print(f"\n== 3. 名含「新架构」的群: {len(all_rooms)} 个, 其中已绑定 {bound_cnt} 个")
        unbound_sample = [x["room_name"] for x in all_rooms if not x["bound"]][:8]
        if unbound_sample:
            print("   未绑定样例:", "; ".join(unbound_sample))
        ev_arch = await conn.fetch(
            "SELECT room_name, count(*) c FROM reply_timeout_events "
            "WHERE is_deleted = 0 AND room_name LIKE '%新架构%' GROUP BY 1 ORDER BY 2 DESC LIMIT 8"
        )
        print(f"   「新架构」群命中事件: {sum(x['c'] for x in ev_arch)} 条")
        for x in ev_arch:
            print(f"     {x['room_name']}: {x['c']} 条")

        # ── 4. 周玟名下群近 2 日 would-be 超时候选 ────────
        if staff:
            zhou_rooms = {
                x["roomid"]
                for x in await conn.fetch(
                    "SELECT roomid FROM room_bindings WHERE is_deleted = 0 AND target_type = 'staff' AND target_id = $1",
                    staff["id"],
                )
            }
            wl_rows = await conn.fetch(
                "SELECT value FROM system_configs WHERE key = 'reply_timeout.whitelist' AND is_deleted = 0"
            )
            custom = []
            if wl_rows:
                try:
                    v = json.loads(wl_rows[0]["value"])
                    if isinstance(v, list):
                        custom = v
                except Exception:
                    pass

            def whitelisted(content: str) -> bool:
                if content in PRESET_WHITELIST_WORDS:
                    return True
                for e in custom:
                    w = str(e.get("word", "") or "").strip()
                    if not w:
                        continue
                    if e.get("mode") == "exact":
                        if content == w:
                            return True
                    elif w in content:
                        return True
                return False

            open_first: Dict[str, int] = {}
            closed_over = 0
            still_over: List[Tuple[str, int]] = []
            for d in (date(2026, 11, 12), date(2026, 11, 13)):
                async with conn.transaction():
                    cur = conn.cursor("SELECT roomid, messages_json FROM chat_record_days WHERE collect_date = $1", d)
                    async for row in cur:
                        if row["roomid"] not in zhou_rooms:
                            continue
                        msgs = sorted(
                            (
                                m
                                for m in load(row["messages_json"])
                                if isinstance(m, dict) and m.get("msgid") and m.get("msgtime")
                            ),
                            key=lambda m: m.get("msgtime", 0),
                        )
                        for m in msgs:
                            st = m.get("sender_type", 4)
                            mt = int(m["msgtime"])
                            if st in (3, 4):
                                content = str(m.get("content") or "").strip()
                                if whitelisted(content):
                                    continue
                                if row["roomid"] not in open_first:
                                    open_first[row["roomid"]] = mt
                            elif st in (1, 2):
                                first = open_first.pop(row["roomid"], None)
                                if first is not None and (mt - first) // 1000 >= 600:
                                    closed_over += 1
            now_ms = int(datetime.now(tz=CST).timestamp() * 1000)
            names = {x["roomid"]: x["room_name"] for x in all_rooms}
            for rid, first in open_first.items():
                wait = (now_ms - first) // 1000
                if wait >= 600:
                    still_over.append((names.get(rid, rid), wait))
            print(
                f"\n== 4. 周玟名下群近 2 日模拟: 闭合前已超600s的回合 {closed_over} 个; 当前仍开放已超600s {len(still_over)} 个"
            )
            for n, w in sorted(still_over, key=lambda x: -x[1])[:5]:
                print(f"     {n}: 已等 {w // 60} 分钟")
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
