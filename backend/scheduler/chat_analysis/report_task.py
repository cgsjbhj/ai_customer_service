#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: report_task.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告定时任务 — 每日凌晨 03:00（Asia/Shanghai）处理前一日数据

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.repositories.chat_analysis_report import ChatAnalysisReportRepository
from app.services.chat_analysis_report import ChatAnalysisReportService
from scheduler.chat_analysis.monthly_report_task import run_monthly_chat_analysis_report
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
    每日聊天分析报告批处理：回收僵死 generating，清空并重生成前一日 day + evening + night 三时段。
    LLM 分析（意图分类 + 三维）按日期执行一次、三时段报告复用（process_date 编排）。
    部署层可通过 ``CHAT_ANALYSIS_LLM_ENABLED=false`` 关闭 LLM 调用（skip_llm 模式，
    报告仍生成配对/KPI/行为数据，代码能力保留）；``CHAT_ANALYSIS_MAX_LLM_ROOMS``
    可将 LLM 分析限定为消息最多的前 N 个群。

    链式月报：运行日为每月 1 号时，日报主体完成后自动执行月报任务（生成并推送上月月报），
    保证"日报任务结束后执行"的先后顺序；月报异常仅记日志，不影响本任务结果。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    today = datetime.now(CST).date()
    target = today - timedelta(days=1)
    reclaimed = await reclaim_stale_generating(ctx.db, ChatAnalysisReportRepository)
    skip_llm = not settings.CHAT_ANALYSIS_LLM_ENABLED
    if skip_llm:
        logger.info("聊天分析报告 LLM 调用已被关闭（CHAT_ANALYSIS_LLM_ENABLED=false），以 skip_llm 模式运行")
    service = ChatAnalysisReportService(ctx.db)
    outcomes = await service.process_date(
        target,
        clear_existing=True,
        skip_llm=skip_llm,
        max_llm_rooms=settings.CHAT_ANALYSIS_MAX_LLM_ROOMS,
    )
    logger.info(
        "聊天分析报告批处理完成: date={} outcomes={} reclaimed={}",
        target.isoformat(),
        outcomes,
        reclaimed,
    )
    if today.day == 1:
        try:
            await run_monthly_chat_analysis_report(ctx)
        except Exception:
            logger.exception("链式月报任务执行异常（不影响日报结果）")
            await ctx.db.rollback()
