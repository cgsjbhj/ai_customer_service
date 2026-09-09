#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: share_push_task.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 报告分享链接定时推送任务 — 每日 09:30（Asia/Shanghai）为前一日成功报告签发分享链接，
#        汇总为一条企微 markdown 推送；REPORT_SHARE_AUTO_PUSH 开关控制（默认关闭）

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.core.wecom_app_client import send_markdown_to_configured
from app.repositories.chat_analysis_report import MONTH_SLOT, ChatAnalysisReportRepository
from app.services.chat_report_share_service import (
    ChatReportShareService,
    build_aggregate_push_content,
)
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))


@task(
    id="daily_chat_report_share_push",
    name="每日报告分享链接推送",
    hour="9",
    minute="30",
)
async def daily_chat_report_share_push(ctx: TaskContext) -> None:
    """
    每日 09:30 推送前一日报告分享链接：开关开启时，为前一日 succeeded 的各时段报告
    签发（或复用）分享链接，汇总为一条 markdown 推送；无成功报告跳过仅记日志。
    单时段签发失败不中断其余时段。month 槽（月报）不参与本推送 —— 月报由月报任务
    在生成后即时推送，避免月末次日日报推送夹带月报链接。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    if not settings.REPORT_SHARE_AUTO_PUSH:
        logger.info("报告分享链接推送跳过：REPORT_SHARE_AUTO_PUSH=false")
        return

    target = datetime.now(CST).date() - timedelta(days=1)
    reports = [
        r
        for r in await ChatAnalysisReportRepository(ctx.db).list_succeeded_by_date(target)
        if r.time_slot != MONTH_SLOT
    ]
    if not reports:
        logger.info("报告分享链接推送跳过：{} 无成功报告", target.isoformat())
        return

    service = ChatReportShareService(ctx.db)
    # 提前取出时段：create_or_reuse 内部 commit 会 expire 全部 ORM 对象，
    # 循环内再访问 report.time_slot 会触发懒加载 MissingGreenlet
    slots = [r.time_slot for r in reports]
    items = {}
    for slot in slots:
        try:
            share_url, _ = await service.create_or_reuse(target.isoformat(), slot)
            items[slot] = share_url
        except Exception:
            logger.exception(
                "报告分享链接签发失败（跳过该时段）: date={} slot={}",
                target.isoformat(),
                slot,
            )
            await ctx.db.rollback()

    if not items:
        logger.warning("报告分享链接推送跳过：{} 各时段签发均失败", target.isoformat())
        return

    result = await send_markdown_to_configured(build_aggregate_push_content(items, target.isoformat()))
    if result.ok:
        logger.info("报告分享链接推送成功: date={} slots={}", target.isoformat(), sorted(items))
    else:
        logger.warning("报告分享链接推送失败: date={} errmsg={}", target.isoformat(), result.errmsg)
