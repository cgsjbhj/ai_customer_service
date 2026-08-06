#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: report_task.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告定时任务 — 每日凌晨 03:00（Asia/Shanghai）处理前一日数据

from datetime import datetime, timedelta, timezone

from app.repositories.chat_analysis_report import ChatAnalysisReportRepository
from app.services.chat_analysis_report import ChatAnalysisReportService
from scheduler.reclaim import reclaim_stale_generating
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))


@task(
    id="daily_chat_analysis_report",
    name="每日聊天记录分析报告",
    hour="3",
    minute="0",
)
async def daily_chat_analysis_report(ctx: TaskContext) -> None:
    """
    每日聊天分析报告批处理：回收僵死 generating，清空并重生成前一日 day + evening 两时段。
    报告生成完成后由 process_date 自动触发企微推送。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    today = datetime.now(CST).date()
    target = today - timedelta(days=1)
    reclaimed = await reclaim_stale_generating(ctx.db, ChatAnalysisReportRepository)
    service = ChatAnalysisReportService(ctx.db)
    outcomes = await service.process_date(target, clear_existing=True)
    logger.info(
        "聊天分析报告批处理完成: date=%s outcomes=%s reclaimed=%s",
        target.isoformat(),
        outcomes,
        reclaimed,
    )
