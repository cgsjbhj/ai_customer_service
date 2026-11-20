#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: dryrun_any_staff_replay.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 只读干跑：用 timeout-any-staff-reply 新口径（任一员工回复即结束等待 + 替回剔除）
#        完整重放近 N 天配对（含回合边界/结束语过滤/时段窗口/当前绑定），与存量事件逐日对比，
#        估算口径切换后未回复数/超时数变化。不写任何数据。
#        近似项：绑定按当前时点解析（存量事件按当日绑定打标）；LLM 意图排除不可离线复现（略）。

import asyncio
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.services.chat_analysis_report import TIME_SLOTS, ChatAnalysisReportService  # noqa: E402
from app.services.chat_analysis_pairing import ReplyPairingService  # noqa: E402
from app.services.room_service import map_roomid_to_bound_responders  # noqa: E402
from app.services.timeout_specification import TimeoutSpecification  # noqa: E402
from app.core.config import settings  # noqa: E402

CST = timezone(timedelta(hours=8))
DAYS = 7


def _slot_window_ms(day: date, slot: str) -> Tuple[int, int]:
    h1, m1, h2, m2 = TIME_SLOTS[slot]
    start = datetime(day.year, day.month, day.day, h1, m1, tzinfo=CST)
    if h2 == 24:
        end = datetime(day.year, day.month, day.day, tzinfo=CST) + timedelta(days=1)
    else:
        end = datetime(day.year, day.month, day.day, h2, m2, tzinfo=CST)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    start_day = date.today() - timedelta(days=DAYS)
    days = [start_day + timedelta(days=i) for i in range(DAYS)]
    pairing = ReplyPairingService()
    # 离线对账脚本保持 env 阈值口径（无控制中心会话上下文）；线上日报判定走控制中心（spec: chat-reply-timeout-metric）
    spec = TimeoutSpecification(settings.CHAT_ANALYSIS_TIMEOUT_SECONDS)

    async with AsyncSessionLocal() as db:
        # 存量事件计数（按日+槽）
        stored: Dict[Tuple[str, str], Dict[str, int]] = {}
        rows = await db.execute(
            text(
                "select report_date, time_slot, "
                "count(*) filter (where reply_msgid is null) as unanswered, "
                "count(*) filter (where is_timeout) as timeout_cnt "
                "from chat_analysis_reply_events where report_date >= :d and is_deleted = 0 "
                "group by report_date, time_slot"
            ),
            {"d": start_day},
        )
        for rd, slot, unans, tmo in rows.fetchall():
            stored[(str(rd), slot)] = {"unanswered": unans, "timeout": tmo, "total": unans + tmo + 0}

        # 消息（近 N 天）
        rows = await db.execute(
            text(
                "select roomid, room_name, collect_date, messages_json from chat_record_days where collect_date >= :d"
            ),
            {"d": start_day},
        )
        by_day: Dict[date, List[Tuple[str, str, List[Dict[str, Any]]]]] = {}
        for roomid, room_name, cd, mj in rows.fetchall():
            msgs = json.loads(mj) if isinstance(mj, str) else (mj or [])
            by_day.setdefault(cd, []).append((roomid, room_name or "", msgs))

        roomid_name_pairs = sorted({(r, n or None) for groups in by_day.values() for r, n, _ in groups})
        # 当前绑定统一口径与槽无关；legacy 口径带时段维度，此处以 day 槽近似
        bindings_map = await map_roomid_to_bound_responders(db, roomid_name_pairs, "day")

        print(f"窗口 {start_day} ~ {days[-1]}（绑定按当前时点解析；LLM 意图排除未复现）")
        print("date        slot     | 旧未回 旧超时 | 新未回 新超时 新剔除")
        tot = {"old_unans": 0, "old_tmo": 0, "new_unans": 0, "new_tmo": 0, "excluded": 0}
        for day in days:
            groups = by_day.get(day) or []
            if not groups:
                continue
            exclude = ChatAnalysisReportService._deterministic_ending_msgids(groups)
            for slot in ("day", "evening", "night"):
                s_ms, e_ms = _slot_window_ms(day, slot)
                new_unans = new_tmo = excluded = answered = 0
                for roomid, _, msgs in groups:
                    filtered = [m for m in msgs if m.get("msgid") not in exclude]
                    resolution = bindings_map.get(roomid)
                    bound = resolution.responder_wx_user_ids if resolution else None
                    msgid2sender = {m["msgid"]: m for m in msgs}
                    for pe in pairing.pair(filtered, slot_start_ms=s_ms, slot_end_ms=e_ms):
                        replier = None
                        if pe.responder_type == 2 and pe.reply_msgid:
                            replier = (msgid2sender.get(pe.reply_msgid) or {}).get("from_user")
                            if bound is not None and replier not in bound:
                                excluded += 1
                                continue
                        if pe.reply_msgid is None:
                            new_unans += 1
                        elif spec.is_satisfied(pe.reply_duration_seconds):
                            new_tmo += 1
                old = stored.get((str(day), slot))
                old_unans = old["unanswered"] if old else 0
                old_tmo = old["timeout"] if old else 0
                tot["old_unans"] += old_unans
                tot["old_tmo"] += old_tmo
                tot["new_unans"] += new_unans
                tot["new_tmo"] += new_tmo
                tot["excluded"] += excluded
                print(f"{day}  {slot:8s} | {old_unans:6d} {old_tmo:6d} | {new_unans:6d} {new_tmo:6d} {excluded:6d}")
        print(
            f"合计: 旧未回={tot['old_unans']} 新未回={tot['new_unans']}；"
            f"旧超时={tot['old_tmo']} 新超时={tot['new_tmo']}；替回剔除={tot['excluded']}"
        )


asyncio.run(main())
