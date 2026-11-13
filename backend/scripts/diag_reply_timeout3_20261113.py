#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: diag_reply_timeout3_20261113.py
# @Author: claude
# @Date: 2026/11/13
# @Desc: 一次性只读诊断(三) — 值班号画像 + 消费者 pod 存活性旁证：
#        1) 值班号 GuanMaiKeFu* 是否在 staffs 表、是否被绑定到群；
#        2) 值班号消息在 messages_json 里的 sender_type 标注（抽样）；
#        3) 历史月份 sender_type=1 是否出现过（机器人曾经活过吗）；
#        4) conversations 表新鲜度（消费者 pod 弱信号）。

import asyncio
import json
import sys
from collections import Counter
from datetime import date
from typing import Dict

import asyncpg

DSN = "REDACTED_DSN"


def load(raw):
    if isinstance(raw, str):
        return json.loads(raw)
    return raw or []


async def main() -> None:
    conn = await asyncpg.connect(DSN, server_settings={"statement_timeout": "300000"})
    try:
        # ── 1. 值班号在 staffs 表 ────────────────────────
        rows = await conn.fetch(
            "SELECT id, wx_user_id, name, is_active, is_deleted, department_id "
            "FROM staffs WHERE wx_user_id ILIKE 'GuanMaiKeFu%'"
        )
        print(f"== 1. staffs 表中 GuanMaiKeFu*: {len(rows)} 人")
        duty_ids = []
        for r in rows:
            print(
                f"   id={r['id']} wx={r['wx_user_id']} name={r['name']} active={r['is_active']} deleted={r['is_deleted']}"
            )
            duty_ids.append(r["id"])
        if duty_ids:
            binds = await conn.fetch(
                "SELECT roomid FROM room_bindings WHERE is_deleted=0 AND target_type='staff' "
                "AND target_id = ANY($1::int[])",
                duty_ids,
            )
            print(f"   被绑定到 {len(binds)} 个群（活跃绑定行）")

        # ── 2. 值班号消息 sender_type 抽样（11-12 全天）──
        duty_types: Counter = Counter()
        sample_shown = 0
        async with conn.transaction():
            cur = conn.cursor("SELECT messages_json FROM chat_record_days WHERE collect_date = $1", date(2026, 11, 12))
            async for row in cur:
                for m in load(row["messages_json"]):
                    if not isinstance(m, dict) or not m.get("msgid"):
                        continue
                    fu = str(m.get("from_user") or "")
                    if fu.startswith("GuanMaiKeFu"):
                        duty_types[m.get("sender_type", -1)] += 1
                        if sample_shown < 3:
                            print(
                                f"   样本: from_user={fu} sender_type={m.get('sender_type')} msgtype={m.get('msgtype')}"
                            )
                            sample_shown += 1
        print(f"== 2. 11-12 值班号消息 sender_type 分布: {dict(duty_types)}")

        # ── 3. 历史 sender_type=1 是否出现过 ─────────────
        print("== 3. 历史抽样 sender_type=1 计数:")
        for d in (date(2026, 10, 15), date(2026, 9, 15), date(2026, 8, 15)):
            c: Counter = Counter()
            async with conn.transaction():
                cur2 = conn.cursor("SELECT messages_json FROM chat_record_days WHERE collect_date = $1", d)
                async for row in cur2:
                    for m in load(row["messages_json"]):
                        if isinstance(m, dict) and m.get("msgid"):
                            c[m.get("sender_type", -1)] += 1
            print(f"   {d}: {dict(c)}")

        # ── 4. conversations 新鲜度 ─────────────────────
        try:
            r = await conn.fetchrow("SELECT count(*) n, max(created_at) mx FROM conversations")
            print(f"== 4. conversations: {r['n']} 行, 最新 created_at={r['mx']}")
        except Exception as exc:
            print(f"== 4. conversations 查询失败: {exc}")
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
