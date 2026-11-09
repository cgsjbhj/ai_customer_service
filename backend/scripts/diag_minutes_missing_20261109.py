#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_minutes_missing_20261109.py
# @Author: AI
# @Date: 2026/11/9
# @Desc: 一次性诊断脚本（只读）— 排查「群里已发实施/回访纪要但聊天分析报告未抓取」：
#        A) 生产启用的实施组及成员 wx_user_id 并集；
#        B) 近几日 chat_record_days 中含「纪要」标记的原始消息（sender_type/发送人/正文形态）；
#        C) 对应日期 chat_analysis_reports 的 minutes_json 与生成状态；
#        D) 用与 minutes_parser 相同的正则复判每条消息是否可识别。

import asyncio
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import asyncpg

CST = timezone(timedelta(hours=8))
DSN = "REDACTED_DSN"
START_DATE = date(2026, 11, 4)
END_DATE = date(2026, 11, 9)

# 与 app/services/minutes_parser.py 完全一致
_MARKER_RE = re.compile(r"^【#{1,2}(实施纪要|回访纪要)#{1,2}】")


def detect_minutes(content: str) -> Optional[Tuple[str, str]]:
    """复刻 minutes_parser.detect_minutes（NFKC + strip + 行首标记）。"""
    if not content:
        return None
    normalized = unicodedata.normalize("NFKC", content).strip()
    m = _MARKER_RE.match(normalized)
    if m is None:
        return None
    return m.group(1), normalized[m.end() :].strip()


def fmt(ms: int) -> str:
    if not ms:
        return "<no-ts>"
    return datetime.fromtimestamp(ms / 1000, tz=CST).strftime("%m-%d %H:%M:%S")


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "60000"})
    try:
        # ── A. 启用的实施组与成员 ───────────────────────────────
        groups = await conn.fetch(
            """
            SELECT g.id, g.name, g.is_active
            FROM implementation_groups g
            WHERE g.is_deleted = 0
            ORDER BY g.id
            """
        )
        print(f"== A. implementation_groups 全部 {len(groups)} 行：")
        member_wx: Dict[str, str] = {}
        for g in groups:
            members = await conn.fetch(
                """
                SELECT s.id, s.name, s.wx_user_id
                FROM implementation_group_members m
                JOIN staffs s ON s.id = m.staff_id AND s.is_deleted = 0
                WHERE m.implementation_group_id = $1
                  AND EXISTS (SELECT 1 FROM implementation_groups g2
                              WHERE g2.id = m.implementation_group_id AND g2.is_deleted = 0)
                """,
                g["id"],
            )
            print(
                f"  [id={g['id']}] {g['name']} active={g['is_active']} 成员{len(members)}人: "
                + "; ".join(f"{s['name']}({s['wx_user_id'] or '无wx'})" for s in members)
            )
            if g["is_active"]:
                for s in members:
                    if s["wx_user_id"]:
                        member_wx[s["wx_user_id"]] = f"{s['name']}@{g['name']}"
        print(f"  → 启用组成员 wx 并集 {len(member_wx)} 人")

        # ── B. 近几日含「纪要」的群消息 ─────────────────────────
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
        print(f"\n== B. {START_DATE}~{END_DATE} 群日记录 {len(records)} 条，扫描含「纪要」消息：")
        hits = 0
        for rec in records:
            msgs = rec["messages_json"]
            if isinstance(msgs, str):
                msgs = json.loads(msgs) if msgs else []
            for msg in msgs:
                content = str(msg.get("content") or "")
                if "纪要" not in content:
                    continue
                hits += 1
                detected = detect_minutes(content)
                sender = str(msg.get("from_user") or "")
                in_group = member_wx.get(sender, "")
                print(
                    f"  [{fmt(int(msg.get('msgtime') or 0))}] room={rec['room_name'] or rec['roomid']}\n"
                    f"    sender_type={msg.get('sender_type')} from={sender}({msg.get('from_user_name')}) "
                    f"在实施组: {in_group or '否'}\n"
                    f"    正文前80字: {content[:80]!r}\n"
                    f"    detect_minutes → {detected[0] if detected else '未命中'}"
                )
        if hits == 0:
            print("  （无任何含「纪要」的消息！）")

        # ── C. 对应日期报告的 minutes 状态 ─────────────────────
        reports = await conn.fetch(
            """
            SELECT report_date, time_slot, status, generated_at, retry_count,
                   minutes_json::text AS minutes_text
            FROM chat_analysis_reports
            WHERE report_date BETWEEN $1 AND $2
            ORDER BY report_date, time_slot
            """,
            START_DATE,
            END_DATE,
        )
        print(f"\n== C. {START_DATE}~{END_DATE} 报告 {len(reports)} 行：")
        for r in reports:
            gen = r["generated_at"].strftime("%m-%d %H:%M") if r["generated_at"] else "-"
            mj = json.loads(r["minutes_text"]) if r["minutes_text"] else None
            print(
                f"  {r['report_date']} {r['time_slot']:<7} status={r['status']:<10} "
                f"retry={r['retry_count']} generated={gen} "
                f"minutes={'无' if mj is None else f'{len(r["minutes_text"])}字符'}"
            )
            if mj:
                print(
                    f"      impl_count={mj.get('impl_count')} visit_count={mj.get('visit_count')} entries={len(mj.get('entries') or [])}"
                )
                print(f"      summary: {json.dumps(mj.get('summary'), ensure_ascii=False)[:300]}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
