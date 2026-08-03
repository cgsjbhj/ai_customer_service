#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天摘要受控手动执行入口

import argparse
import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app.core.database import AsyncSessionLocal
from app.services.group_daily_chat_summary import GroupDailyChatSummaryService


def parse_args() -> argparse.Namespace:
    """
    解析受控手动执行参数。
    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="生成指定日期的群日聊天运营摘要")
    parser.add_argument("--date", dest="collect_date", default=None, help="ISO 日期，默认上海时区昨天")
    parser.add_argument("--roomid", default=None, help="可选单群 ID")
    return parser.parse_args()


async def run(collect_date: date, roomid: Optional[str]) -> int:
    """
    调用与定时任务一致的批处理服务。
    :param collect_date: 目标采集日期
    :type collect_date: date
    :param roomid: 可选群 ID
    :type roomid: Optional[str]
    :return: 失败数
    :rtype: int
    """
    async with AsyncSessionLocal() as db:
        result = await GroupDailyChatSummaryService(db).process_dates([collect_date], roomid)
    print(
        f"date={collect_date.isoformat()} scanned={result['scanned']} succeeded={result['succeeded']} "
        f"skipped={result['skipped']} failed={result['failed']}"
    )
    return result["failed"]


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    default_date = datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=1)
    collect_date = date.fromisoformat(args.collect_date) if args.collect_date else default_date
    raise SystemExit(asyncio.run(run(collect_date, args.roomid)))


if __name__ == "__main__":
    main()
