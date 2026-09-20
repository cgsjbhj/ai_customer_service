#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_reply_stats_20260914.py
# @Author: claude
# @Date: 2026/09/15
# @Desc: 一次性诊断脚本（只读）— 排查 2026-09-14 报告中 GuanMaiKeFu3 回复群 34 / 消息数 0 的成因：
#        1) 三槽 group_reply_stats 中该账号条目；2) 当日原始消息 msgtime 分布与槽位归属；
#        3) 配对事件跨窗补计命中；4) 复算两列统计验证口径假设。

import asyncio
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Set, Tuple

import asyncpg

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
REPORT_DATE = date(2026, 9, 14)
SLOTS: Dict[str, Tuple[int, int, int, int]] = {
    "day": (9, 0, 18, 30),
    "evening": (18, 30, 24, 0),
    "night": (0, 0, 9, 0),
}


def slot_window_ms(d: date, slot: str) -> Tuple[int, int]:
    """与 backend/app/services/chat_analysis_report.py:_slot_window_ms 完全一致的窗口计算。"""
    sh, sm, eh, em = SLOTS[slot]
    start = datetime(d.year, d.month, d.day, sh, sm, tzinfo=CST)
    if eh == 24:
        end = datetime(d.year, d.month, d.day, tzinfo=CST) + timedelta(days=1)
    else:
        end = datetime(d.year, d.month, d.day, eh, em, tzinfo=CST)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def fmt(ms: int) -> str:
    if ms <= 0:
        return f"<invalid:{ms}>"
    return datetime.fromtimestamp(ms / 1000, tz=CST).strftime("%m-%d %H:%M:%S")


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "60000"})
    try:
        # ── A. 三槽报告中的 GuanMaiKeFu 条目 ─────────────────────
        rows = await conn.fetch(
            "SELECT time_slot, status, generated_at, group_reply_stats_json "
            "FROM chat_analysis_reports WHERE report_date = $1 ORDER BY time_slot",
            REPORT_DATE,
        )
        print(f"== A. chat_analysis_reports @ {REPORT_DATE}（{len(rows)} 行）")
        wxid: str = ""
        for r in rows:
            stats = r["group_reply_stats_json"]
            if isinstance(stats, str):
                stats = json.loads(stats) if stats else {}
            items = (stats or {}).get("items") or []
            hits = [
                it
                for it in items
                if "guanmaikefu" in str(it.get("responder_wx_user_id", "")).lower()
                or "guanmaikefu" in str(it.get("staff_name", "")).lower()
            ]
            for it in hits:
                wxid = wxid or str(it.get("responder_wx_user_id", ""))
                print(
                    f"  slot={r['time_slot']:<8} status={r['status']:<10} wxid={it.get('responder_wx_user_id')} "
                    f"name={it.get('staff_name')!r} 回复群={it.get('replied_room_count')} 消息数={it.get('message_count')}"
                )
        if not wxid:
            print("  !! 三槽报告中均未找到 GuanMaiKeFu* 条目")
            return

        # ── B. 当日原始消息：该账号全部消息的时间分布 ─────────────
        recs = await conn.fetch(
            "SELECT roomid, room_name, messages_json FROM chat_record_days WHERE collect_date = $1",
            REPORT_DATE,
        )
        print(f"\n== B. chat_record_days @ {REPORT_DATE}（{len(recs)} 群）账号 {wxid} 的全部消息")
        msgs: List[Dict[str, Any]] = []
        sender_types: Counter = Counter()
        rooms: Set[str] = set()
        for rec in recs:
            raw = rec["messages_json"]
            arr = json.loads(raw) if isinstance(raw, str) else (raw or [])
            for m in arr:
                if str(m.get("from_user") or "") != wxid:
                    continue
                sender_types[int(m.get("sender_type") or 0)] += 1
                if int(m.get("sender_type") or 0) != 2:
                    continue
                msgs.append(
                    {
                        "msgid": str(m.get("msgid") or ""),
                        "msgtime": int(m.get("msgtime") or 0),
                        "roomid": rec["roomid"],
                        "room_name": rec["room_name"] or "",
                    }
                )
                rooms.add(rec["roomid"])
        print(f"  sender_type 分布: {dict(sender_types)}")
        print(f"  sender_type=2 消息: {len(msgs)} 条，覆盖 {len(rooms)} 个群（整天口径回复群应为 {len(rooms)}）")

        day0, day1 = slot_window_ms(REPORT_DATE, "evening")[0], slot_window_ms(REPORT_DATE, "evening")[1]
        anomalies = [m for m in msgs if m["msgtime"] <= 0 or m["msgtime"] < 10**12 or not (day0 <= m["msgtime"] < day1)]
        if anomalies:
            print(
                f"  !! msgtime 异常（0/秒级/超出当日）: {len(anomalies)} 条，示例: "
                + ", ".join(fmt(m["msgtime"]) for m in anomalies[:5])
            )

        hours: Counter = Counter(
            datetime.fromtimestamp(m["msgtime"] / 1000, tz=CST).hour if m["msgtime"] > 10**12 else -1 for m in msgs
        )
        print(f"  小时分布(CST): {dict(sorted(hours.items(), key=lambda kv: kv[0]))}")
        msgs.sort(key=lambda m: m["msgtime"])
        print(f"  首条 {fmt(msgs[0]['msgtime']) if msgs else '-'}  末条 {fmt(msgs[-1]['msgtime']) if msgs else '-'}")

        # ── C. 配对事件跨窗补计 + 分槽复算两列统计 ────────────────
        print("\n== C. 分槽复算（对照报告数字）")
        ev = await conn.fetch(
            "SELECT time_slot, reply_msgid FROM chat_analysis_reply_events "
            "WHERE report_date = $1 AND responder_wx_user_id = $2 AND reply_msgid IS NOT NULL",
            REPORT_DATE,
            wxid,
        )
        extra_by_slot: Dict[str, Set[str]] = {"day": set(), "evening": set(), "night": set()}
        for e in ev:
            extra_by_slot.setdefault(e["time_slot"], set()).add(e["reply_msgid"])
        print(f"  该账号作为回复人的配对事件: {len(ev)} 条 { ({k: len(v) for k, v in extra_by_slot.items()}) }")
        for slot in ("day", "evening", "night"):
            s, t = slot_window_ms(REPORT_DATE, slot)
            extra = extra_by_slot.get(slot, set())
            counted = [m for m in msgs if s <= m["msgtime"] < t or m["msgid"] in extra]
            slot_rooms = {m["roomid"] for m in counted}
            via_extra = [m for m in counted if not (s <= m["msgtime"] < t)]
            print(
                f"  slot={slot:<8} 窗口内+补计消息={len(counted)}（其中跨窗补计 {len(via_extra)}）"
                f" 槽内去重群={len(slot_rooms)} 整天去重群={len(rooms)}"
            )
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
