#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_reply_timeout_20261113.py
# @Author: claude
# @Date: 2026/11/13
# @Desc: 一次性只读诊断 — 排查「超时提醒已开启但从未提醒」：
#        A) 控制中心 reply_timeout.* 配置实际值；B) reply_timeout_events 落库情况；
#        C) 绑定规模；D) chat_record_days 采集新鲜度与 sender_type 分布；
#        E) 关键对照：按原始消息模拟回合状态机，统计“本应触发提醒”的回合数（区分绑定/未绑定群）。

import asyncio
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import asyncpg

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
DAYS: Tuple[date, ...] = (date(2026, 11, 11), date(2026, 11, 12), date(2026, 11, 13))
DEFAULT_THRESHOLD_S = 900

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


def fmt_dt(v: Any) -> str:
    if v is None:
        return "-"
    return v.strftime("%m-%d %H:%M:%S")


def is_whitelisted(content: str, custom: List[Dict[str, Any]]) -> bool:
    """与 app.services.reply_timeout_rules.is_whitelisted 同口径（只读复刻）。"""
    if content in PRESET_WHITELIST_WORDS:
        return True
    for entry in custom:
        word = str(entry.get("word", "") or "").strip()
        if not word:
            continue
        if entry.get("mode") == "exact":
            if content == word:
                return True
        elif word in content:
            return True
    return False


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "300000"})
    try:
        # ── A. 控制中心配置 ─────────────────────────────────
        cfg_rows = await conn.fetch(
            "SELECT key, value, updated_by, updated_at FROM system_configs "
            "WHERE key LIKE 'reply_timeout%' AND is_deleted = 0 ORDER BY key"
        )
        print(f"== A. system_configs reply_timeout.*（{len(cfg_rows)} 行）")
        threshold_s = DEFAULT_THRESHOLD_S
        custom_whitelist: List[Dict[str, Any]] = []
        for r in cfg_rows:
            print(f"   {r['key']} = {r['value']}  (by {r['updated_by']} @ {fmt_dt(r['updated_at'])})")
            if r["key"] == "reply_timeout.threshold_seconds":
                try:
                    threshold_s = int(json.loads(r["value"]))
                except Exception:
                    pass
            if r["key"] == "reply_timeout.whitelist":
                try:
                    loaded = json.loads(r["value"])
                    if isinstance(loaded, list):
                        custom_whitelist = loaded
                except Exception:
                    pass
        print(f"   → 生效阈值(模拟用): {threshold_s}s, 自定义白名单 {len(custom_whitelist)} 条")

        # ── B. 事件表 ──────────────────────────────────────
        ev_total = await conn.fetchval("SELECT count(*) FROM reply_timeout_events")
        ev_active = await conn.fetchval("SELECT count(*) FROM reply_timeout_events WHERE is_deleted = 0")
        print(f"\n== B. reply_timeout_events: 总数 {ev_total}, 未删 {ev_active}")
        if ev_total:
            rows = await conn.fetch(
                "SELECT status, count(*) c, min(reminded_at) mn, max(reminded_at) mx "
                "FROM reply_timeout_events WHERE is_deleted = 0 GROUP BY status"
            )
            for r in rows:
                print(f"   {r['status']}: {r['c']} 条  ({fmt_dt(r['mn'])} ~ {fmt_dt(r['mx'])})")
            daily = await conn.fetch(
                "SELECT reminded_at::date d, count(*) c FROM reply_timeout_events "
                "WHERE is_deleted = 0 GROUP BY 1 ORDER BY 1 DESC LIMIT 10"
            )
            for r in daily:
                print(f"   {r['d']}: {r['c']} 条")

        # ── C. 绑定规模 ────────────────────────────────────
        b_rooms = await conn.fetchval("SELECT count(DISTINCT roomid) FROM room_bindings WHERE is_deleted = 0")
        b_rows = await conn.fetchval("SELECT count(*) FROM room_bindings WHERE is_deleted = 0")
        print(f"\n== C. room_bindings: {b_rows} 行 / {b_rooms} 个群")

        # ── D/E. 采集新鲜度 + 状态机模拟对照 ────────────────
        fresh = await conn.fetch(
            "SELECT collect_date, count(*) c FROM chat_record_days GROUP BY 1 ORDER BY 1 DESC LIMIT 5"
        )
        print(f"\n== D. chat_record_days 最近日期:")
        for r in fresh:
            print(f"   {r['collect_date']}: {r['c']} 群")

        bound = {r[0] for r in await conn.fetch("SELECT DISTINCT roomid FROM room_bindings WHERE is_deleted = 0")}
        print(f"\n== E. 模拟回合状态机（阈值 {threshold_s}s, 白名单同口径）")
        sender_counts: Counter = Counter()
        # roomid -> open turn first_at (None=无开放回合)；按日期升序处理保持跨夜回合
        open_first: Dict[str, int] = {}
        # 统计
        wouldbe_bound = 0
        wouldbe_unbound = 0
        turns_opened = 0
        closed_waits: List[int] = []
        whitelisted_skipped = 0
        rooms_with_wouldbe = Counter()
        for d in DAYS:
            day_msgs = 0
            async with conn.transaction():
                cur = conn.cursor("SELECT roomid, messages_json FROM chat_record_days WHERE collect_date = $1", d)
                async for row in cur:
                    raw = row["messages_json"]
                    if isinstance(raw, str):
                        raw = json.loads(raw)
                    msgs = [m for m in (raw or []) if isinstance(m, dict) and m.get("msgid") and m.get("msgtime")]
                    msgs.sort(key=lambda m: m.get("msgtime", 0))
                    day_msgs += len(msgs)
                    for m in msgs:
                        st = m.get("sender_type", 4)
                        sender_counts[st] += 1
                        mt = int(m["msgtime"])
                        if st in (3, 4):
                            content = str(m.get("content") or "").strip()
                            if is_whitelisted(content, custom_whitelist):
                                whitelisted_skipped += 1
                                continue
                            if row["roomid"] not in open_first:
                                open_first[row["roomid"]] = mt
                                turns_opened += 1
                        elif st in (1, 2):
                            first = open_first.pop(row["roomid"], None)
                            if first is not None:
                                closed_waits.append((mt - first) // 1000)
            print(f"   {d}: 消息 {day_msgs} 条")

        # 收尾：仍开放的回合按“now - first_at”判定
        now_ms = int(datetime.now(tz=CST).timestamp() * 1000)
        still_open: List[Tuple[str, int]] = [(rid, (now_ms - first) // 1000) for rid, first in open_first.items()]
        for rid, wait in still_open:
            if wait >= threshold_s:
                if rid in bound:
                    wouldbe_bound += 1
                else:
                    wouldbe_unbound += 1
                rooms_with_wouldbe[rid] += 1
        for wait in closed_waits:
            if wait >= threshold_s:
                # 已闭合但闭合前已超时 —— 模拟里无法知道扫描轮是否先于回复命中, 仅计候选
                pass
        # 闭合超时候选数（真实系统里若调度器正常, 这些大概率在被回复前就已被提醒）
        closed_over = sum(1 for w in closed_waits if w >= threshold_s)
        closed_waits.sort()
        p50 = closed_waits[len(closed_waits) // 2] if closed_waits else 0
        p90 = closed_waits[int(len(closed_waits) * 0.9)] if closed_waits else 0

        print(f"   sender_type 分布: {dict(sender_counts)}")
        print(f"   开放回合总数(3天): {turns_opened}, 白名单跳过: {whitelisted_skipped}")
        print(
            f"   闭合回合: {len(closed_waits)} 个, 回复等待 p50={p50}s p90={p90}s max={closed_waits[-1] if closed_waits else 0}s"
        )
        print(f"   闭合前等待≥阈值的回合: {closed_over} 个（真实系统应多数已被提醒）")
        print(f"   当前仍开放且已超阈值: 绑定群 {wouldbe_bound} / 未绑定群 {wouldbe_unbound}")
        sample = sorted(still_open, key=lambda x: -x[1])[:8]
        for rid, wait in sample:
            mark = "绑定" if rid in bound else "未绑定"
            print(f"     [{mark}] {rid} 已等 {wait // 60} 分钟")
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
