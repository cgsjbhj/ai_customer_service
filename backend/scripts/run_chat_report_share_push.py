#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: run_chat_report_share_push.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 报告分享链接企微推送手动执行入口 — 为指定日期 succeeded 报告签发/复用分享链接，
#        汇总一条 markdown 推送（与每日 09:30 定时任务同一链路，但不受 REPORT_SHARE_AUTO_PUSH 开关限制）

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

# 自举 backend 根目录到 sys.path，允许直接 `python scripts/run_chat_report_share_push.py` 执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.exceptions import AppException  # noqa: E402
from app.core.wecom_app_client import send_markdown_to_configured  # noqa: E402
from app.repositories.chat_analysis_report import (
    ChatAnalysisReportRepository,
)  # noqa: E402
from app.services.chat_report_share_service import (  # noqa: E402
    ChatReportShareService,
    build_aggregate_push_content,
)
from utils.logger_setup import logger  # noqa: E402

CST = timezone(timedelta(hours=8))


def parse_args() -> argparse.Namespace:
    """
    解析手动推送参数。

    :return: 命令行参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="推送聊天分析报告分享链接到企微（单日 --date，默认昨天）")
    parser.add_argument("--date", dest="report_date", default=None, help="ISO 日期，默认上海时区昨天")
    parser.add_argument(
        "--slot",
        dest="time_slot",
        default=None,
        choices=["day", "evening", "night"],
        help="仅推送指定时段（默认该日全部 succeeded 时段汇总一条推送）",
    )
    return parser.parse_args()


async def run(report_date: date, time_slot: Optional[str]) -> List[str]:
    """
    为指定日期 succeeded 报告签发/复用分享链接并汇总推送。

    :param report_date: 报告日期
    :type report_date: date
    :param time_slot: 指定时段，None 表示全部 succeeded 时段
    :type time_slot: Optional[str]
    :return: 已推送的时段列表
    :rtype: List[str]
    """
    async with AsyncSessionLocal() as db:
        reports = await ChatAnalysisReportRepository(db).list_succeeded_by_date(report_date)
        if time_slot:
            reports = [r for r in reports if r.time_slot == time_slot]
        if not reports:
            print(f"date={report_date.isoformat()} 无 succeeded 报告，跳过推送")
            return []

        service = ChatReportShareService(db)
        # 提前取出时段：create_or_reuse 内部 commit 会 expire 全部 ORM 对象，
        # 循环内再访问 report.time_slot 会触发懒加载 MissingGreenlet
        slots = [r.time_slot for r in reports]
        items = {}
        for slot in slots:
            try:
                share_url, reused = await service.create_or_reuse(report_date.isoformat(), slot)
                items[slot] = share_url
                print(f"slot={slot} url={share_url} reused={reused}")
            except AppException as exc:
                print(f"slot={slot} 签发跳过: {exc.message}")
            except Exception:
                logger.exception("分享链接签发失败（跳过该时段）: slot={}", slot)
                print(f"slot={slot} 签发失败: 详见日志")
                await db.rollback()

        if not items:
            print("各时段签发均失败，未推送")
            return []

        result = await send_markdown_to_configured(build_aggregate_push_content(items, report_date.isoformat()))
        if result.ok:
            print(f"推送成功: date={report_date.isoformat()} slots={sorted(items)} msgid={result.msgid}")
        else:
            print(f"推送失败: errcode={result.errcode} errmsg={result.errmsg}（链接已签发，可直接使用）")
        return sorted(items)


def main() -> None:
    """运行 CLI 主入口。"""
    args = parse_args()
    report_date = (
        date.fromisoformat(args.report_date) if args.report_date else datetime.now(CST).date() - timedelta(days=1)
    )
    pushed = asyncio.run(run(report_date, args.time_slot))
    raise SystemExit(0 if pushed else 1)


if __name__ == "__main__":
    main()
