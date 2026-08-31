#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_chat_analysis_monthly.py
# @Author: Wsl
# @Date: 2026/8/31
# @Desc: 聊天分析月报受控手动执行入口（--month 指定月份，默认上海时区上个月；--clear 清除既有月报重建）

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# 自举 backend 根目录到 sys.path，允许直接 `python scripts/run_chat_analysis_monthly.py` 执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.services.chat_analysis_monthly import ChatAnalysisMonthlyService  # noqa: E402

CST = timezone(timedelta(hours=8))


def parse_args(argv=None):  # type: ignore[no-untyped-def]
    """
    解析受控手动执行参数。

    :param argv: 可选参数列表（测试注入用），默认走 ``sys.argv``
    :type argv: Optional[List[str]]
    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="生成聊天分析月报（整月一整份，仅纯统计栏目，无 LLM 调用）")
    parser.add_argument(
        "--month",
        dest="month",
        default=None,
        help="目标月份 YYYY-MM（取该月 1 日），默认上海时区上个月",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="先定向删除该月既有月报记录（仅 month 槽，不触碰当月日报）再重建；不加则复用既有月报行（幂等）",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="生成成功后签发分享链接并经企微推送（显式指定则无视 REPORT_SHARE_AUTO_PUSH 开关）",
    )
    return parser.parse_args(argv)


def resolve_month(value: str) -> date:
    """
    解析 --month 参数为目标月份首日。

    :param value: YYYY-MM 字符串
    :type value: str
    :return: 该月 1 日
    :rtype: date
    """
    try:
        year, month = value.split("-")
        return date(int(year), int(month), 1)
    except (ValueError, TypeError):
        print(f"错误: --month({value}) 不是有效的 YYYY-MM")
        raise SystemExit(2) from None


def default_last_month() -> date:
    """
    默认目标月份：上海时区上个月首日（本月 1 号回退一天再取月首日）。

    :return: 上个月 1 日
    :rtype: date
    """
    today = datetime.now(CST).date()
    return (today.replace(day=1) - timedelta(days=1)).replace(day=1)


async def run(month_start: date, clear_existing: bool, push: bool) -> str:
    """
    调用与定时任务一致的处理服务，可选推送。

    :param month_start: 目标月份首日
    :type month_start: date
    :param clear_existing: True 时先清除既有月报记录再重建
    :type clear_existing: bool
    :param push: True 时生成成功后推送分享链接
    :type push: bool
    :return: succeeded / failed
    :rtype: str
    """
    async with AsyncSessionLocal() as db:
        service = ChatAnalysisMonthlyService(db)
        outcome = await service.process_month(month_start, clear_existing=clear_existing)
        print(f"month={month_start.strftime('%Y-%m')} outcome={outcome} clear={clear_existing} push={push}")
        if push and outcome == "succeeded":
            from scheduler.chat_analysis.monthly_report_task import push_monthly_report

            await push_monthly_report(db, month_start)
        return outcome


def main(argv=None) -> None:  # type: ignore[no-untyped-def]
    """运行 CLI 主入口，退出码 0 成功 / 1 失败。"""
    args = parse_args(argv)
    month_start = resolve_month(args.month) if args.month else default_last_month()
    outcome = asyncio.run(run(month_start, args.clear, args.push))
    raise SystemExit(0 if outcome == "succeeded" else 1)


if __name__ == "__main__":
    main()
