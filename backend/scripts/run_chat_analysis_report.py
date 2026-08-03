#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告受控手动执行入口（支持 day/evening 双时段）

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


def parse_args() -> argparse.Namespace:
    """
    解析受控手动执行参数。
    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="生成指定日期的聊天分析报告（day/evening 双时段）")
    parser.add_argument("--date", dest="report_date", default=None, help="ISO 日期，默认上海时区昨天")
    parser.add_argument(
        "--slot",
        dest="time_slot",
        default=None,
        choices=["day", "evening"],
        help="仅生成指定时段（默认 day + evening 都跑）",
    )
    parser.add_argument("--skip-llm", action="store_true", help="跳过 LLM 分析，仅算配对+KPI")
    parser.add_argument("--max-rooms", type=int, default=None, help="LLM 只分析消息最多的前 N 个群")
    parser.add_argument("--no-markdown", action="store_true", help="不生成 Markdown 全文")
    parser.add_argument(
        "--clear",
        action="store_true",
        help="先硬删除该日全部时段的报告+事件，强制重生成（与定时任务行为一致；不加则走幂等，已成功且指纹不变会跳过）",
    )
    return parser.parse_args()


async def run(
    report_date: date,
    time_slots: List[str],
    skip_llm: bool,
    max_llm_rooms: Optional[int],
    markdown: bool,
    clear_existing: bool,
) -> Dict[str, str]:
    """
    调用与定时任务一致的处理服务。
    :return: {time_slot: outcome}
    :rtype: Dict[str, str]
    """
    async with AsyncSessionLocal() as db:
        outcomes = await ChatAnalysisReportService(db).process_date(
            report_date,
            skip_llm=skip_llm,
            max_llm_rooms=max_llm_rooms,
            markdown=markdown,
            time_slots=time_slots,
            clear_existing=clear_existing,
        )
    print(
        f"date={report_date.isoformat()} outcomes={outcomes} "
        f"skip_llm={skip_llm} max_llm_rooms={max_llm_rooms} markdown={markdown} clear={clear_existing}"
    )
    return outcomes


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    default_date = datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1)
    report_date = date.fromisoformat(args.report_date) if args.report_date else default_date
    slots = [args.time_slot] if args.time_slot else None
    outcomes = asyncio.run(
        run(
            report_date,
            slots,
            args.skip_llm,
            args.max_rooms,
            not args.no_markdown,
            args.clear,
        )
    )
    # 任一时段非失败即视为退出码 0
    raise SystemExit(0 if any(v in ("succeeded", "skipped") for v in outcomes.values()) else 1)


if __name__ == "__main__":
    main()
