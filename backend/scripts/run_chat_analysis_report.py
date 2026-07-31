#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_chat_analysis_report.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 聊天分析报告受控手动执行入口

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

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
    parser = argparse.ArgumentParser(description="生成指定日期的聊天分析报告")
    parser.add_argument("--date", dest="report_date", default=None, help="ISO 日期，默认上海时区昨天")
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="跳过 LLM 分析，仅算配对+KPI（主题/未解决/表扬段留空），用于快速验证主链路",
    )
    parser.add_argument(
        "--max-rooms",
        type=int,
        default=None,
        help="LLM 只分析消息最多的前 N 个群（不传=全部群）；配对+KPI 始终全量",
    )
    parser.add_argument(
        "--no-markdown",
        action="store_true",
        help="不生成 Markdown 全文（默认生成，存入 report_markdown 字段供前端下载）",
    )
    return parser.parse_args()


async def run(report_date: date, skip_llm: bool, max_llm_rooms: Optional[int], markdown: bool) -> str:
    """
    调用与定时任务一致的处理服务。
    :param report_date: 目标报告日期
    :type report_date: date
    :param skip_llm: 是否跳过 LLM 分析
    :type skip_llm: bool
    :param max_llm_rooms: LLM 限定的最大群数
    :type max_llm_rooms: Optional[int]
    :param markdown: 是否生成 Markdown 全文
    :type markdown: bool
    :return: 处理结果（succeeded/skipped/failed）
    :rtype: str
    """
    async with AsyncSessionLocal() as db:
        outcome = await ChatAnalysisReportService(db).process_date(
            report_date,
            skip_llm=skip_llm,
            max_llm_rooms=max_llm_rooms,
            markdown=markdown,
        )
    print(
        f"date={report_date.isoformat()} outcome={outcome} skip_llm={skip_llm} max_llm_rooms={max_llm_rooms} markdown={markdown}"
    )
    return outcome


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    default_date = datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1)
    report_date = date.fromisoformat(args.report_date) if args.report_date else default_date
    outcome = asyncio.run(run(report_date, args.skip_llm, args.max_rooms, not args.no_markdown))
    raise SystemExit(0 if outcome in ("succeeded", "skipped") else 1)


if __name__ == "__main__":
    main()
