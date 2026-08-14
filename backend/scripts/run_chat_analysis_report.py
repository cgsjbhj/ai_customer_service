#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告受控手动执行入口（支持单日 --date 或区间 -st/-ed，day/evening/night 三时段）

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

# 自举 backend 根目录到 sys.path，允许直接 `python scripts/run_chat_analysis_report.py` 执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.services.chat_analysis_report import ChatAnalysisReportService  # noqa: E402

CST = timezone(timedelta(hours=8))


def parse_args() -> argparse.Namespace:
    """
    解析受控手动执行参数。

    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="生成聊天分析报告（单日 --date 或区间 -st/-ed，含两端）")
    parser.add_argument("--date", dest="report_date", default=None, help="ISO 日期，默认上海时区昨天（单日）")
    parser.add_argument(
        "-st", "--st", dest="start_date", default=None, help="区间起始 ISO 日期（含），与 -ed 配合批量生成"
    )
    parser.add_argument("-ed", "--ed", dest="end_date", default=None, help="区间结束 ISO 日期（含），缺省=st")
    parser.add_argument(
        "--slot",
        dest="time_slot",
        default=None,
        choices=["day", "evening", "night"],
        help="仅生成指定时段（默认 day + evening + night 都跑）",
    )
    parser.add_argument("--skip-llm", action="store_true", help="跳过 LLM 分析，仅算配对+KPI")
    parser.add_argument("--max-rooms", type=int, default=None, help="LLM 只分析消息最多的前 N 个群")
    parser.add_argument("--no-markdown", action="store_true", help="不生成 Markdown 全文")
    parser.add_argument(
        "--clear",
        action="store_true",
        help="先硬删除该日全部时段的报告+事件，强制重生成（不加则走幂等）",
    )
    return parser.parse_args()


def resolve_dates(args: argparse.Namespace) -> List[date]:
    """
    解析待生成日期列表：-st/-ed 区间优先，其次 --date，最后默认昨天。

    :param args: 命令行参数
    :type args: argparse.Namespace
    :return: 日期列表（升序，含两端）
    :rtype: List[date]
    """
    yesterday = datetime.now(CST).date() - timedelta(days=1)
    if args.start_date:
        start = date.fromisoformat(args.start_date)
        end = date.fromisoformat(args.end_date) if args.end_date else start
        if end < start:
            print(f"错误: -ed({end}) 早于 -st({start})")
            raise SystemExit(2)
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if args.report_date:
        return [date.fromisoformat(args.report_date)]
    return [yesterday]


async def run(
    report_dates: List[date],
    time_slots: Optional[List[str]],
    skip_llm: bool,
    max_llm_rooms: Optional[int],
    markdown: bool,
    clear_existing: bool,
) -> Dict[str, Dict[str, str]]:
    """
    逐日调用与定时任务一致的处理服务。

    :return: {date_iso: {time_slot: outcome}}
    :rtype: Dict[str, Dict[str, str]]
    """
    overall: Dict[str, Dict[str, str]] = {}
    async with AsyncSessionLocal() as db:
        service = ChatAnalysisReportService(db)
        for report_date in report_dates:
            outcomes = await service.process_date(
                report_date,
                skip_llm=skip_llm,
                max_llm_rooms=max_llm_rooms,
                markdown=markdown,
                time_slots=time_slots,
                clear_existing=clear_existing,
            )
            overall[report_date.isoformat()] = outcomes
            print(
                f"date={report_date.isoformat()} outcomes={outcomes} "
                f"skip_llm={skip_llm} max_llm_rooms={max_llm_rooms} markdown={markdown} clear={clear_existing}"
            )
    return overall


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    report_dates = resolve_dates(args)
    time_slots = [args.time_slot] if args.time_slot else None
    overall = asyncio.run(
        run(
            report_dates,
            time_slots,
            args.skip_llm,
            args.max_rooms,
            not args.no_markdown,
            args.clear,
        )
    )
    # 每个日期任一时段非失败即视为该日成功；全部日期成功才退出码 0
    ok = all(any(v in ("succeeded", "skipped") for v in outcomes.values()) for outcomes in overall.values())
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
