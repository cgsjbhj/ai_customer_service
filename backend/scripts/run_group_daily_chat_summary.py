#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天摘要受控手动执行入口（支持单日 --date 或区间 -st/-ed）

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

# 自举 backend 根目录到 sys.path，允许直接 `python scripts/run_group_daily_chat_summary.py` 执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.services.group_daily_chat_summary import (
    GroupDailyChatSummaryService,
)  # noqa: E402

CST = timezone(timedelta(hours=8))


def parse_args() -> argparse.Namespace:
    """
    解析受控手动执行参数。

    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="生成群日聊天运营摘要（单日 --date 或区间 -st/-ed，含两端）")
    parser.add_argument(
        "--date",
        dest="collect_date",
        default=None,
        help="ISO 日期，默认上海时区昨天（单日）",
    )
    parser.add_argument(
        "-st",
        "--st",
        dest="start_date",
        default=None,
        help="区间起始 ISO 日期（含），与 -ed 配合批量生成",
    )
    parser.add_argument(
        "-ed",
        "--ed",
        dest="end_date",
        default=None,
        help="区间结束 ISO 日期（含），缺省=st",
    )
    parser.add_argument("--roomid", default=None, help="可选单群 ID")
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
    if args.collect_date:
        return [date.fromisoformat(args.collect_date)]
    return [yesterday]


async def run(collect_dates: List[date], roomid: Optional[str]) -> int:
    """
    调用与定时任务一致的批处理服务（透传日期列表）。

    :param collect_dates: 目标采集日期列表
    :type collect_dates: List[date]
    :param roomid: 可选群 ID
    :type roomid: Optional[str]
    :return: 失败数
    :rtype: int
    """
    async with AsyncSessionLocal() as db:
        result = await GroupDailyChatSummaryService(db).process_dates(collect_dates, roomid)
    span = f"{collect_dates[0]}~{collect_dates[-1]}" if len(collect_dates) > 1 else collect_dates[0].isoformat()
    print(
        f"dates={len(collect_dates)}({span}) scanned={result['scanned']} succeeded={result['succeeded']} "
        f"skipped={result['skipped']} failed={result['failed']}"
    )
    return result["failed"]


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    collect_dates = resolve_dates(args)
    failed = asyncio.run(run(collect_dates, args.roomid))
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
