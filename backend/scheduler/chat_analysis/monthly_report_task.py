#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: monthly_report_task.py
# @Author: Wsl
# @Date: 2026/8/31
# @Desc: 聊天分析月报任务 — 每月 1 号由日报任务末尾链式触发（不注册独立 cron），生成并推送上月月报

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.core.wecom_app_client import send_markdown_to_configured
from app.repositories.chat_analysis_report import MONTH_SLOT
from app.services.chat_analysis_monthly import ChatAnalysisMonthlyService
from app.services.chat_report_share_service import (
    ChatReportShareService,
    build_monthly_push_content,
)
from scheduler.runner import TaskContext
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))


def _month_end(month_start: date) -> date:
    """
    返回某月最后一天（次月 1 号回退一天，闰年 2 月正确）。

    :param month_start: 月首日
    :type month_start: date
    :return: 该月最后一天
    :rtype: date
    """
    if month_start.month == 12:
        nxt = date(month_start.year + 1, 1, 1)
    else:
        nxt = date(month_start.year, month_start.month + 1, 1)
    return nxt - timedelta(days=1)


async def push_monthly_report(db: Any, month_start: date) -> None:
    """
    为月报签发（或复用）分享链接并经企微推送；推送失败仅记告警不抛异常。

    :param db: 数据库会话
    :type db: Any
    :param month_start: 月报目标月份首日
    :type month_start: date
    :return: None
    :rtype: None
    """
    try:
        share_url, _ = await ChatReportShareService(db).create_or_reuse(_month_end(month_start).isoformat(), MONTH_SLOT)
        result = await send_markdown_to_configured(
            build_monthly_push_content(share_url, month_start.year, month_start.month)
        )
        if result.ok:
            logger.info(
                "月报分享链接推送成功: month={}-{:02d}",
                month_start.year,
                month_start.month,
            )
        else:
            logger.warning(
                "月报分享链接推送失败: month={} errmsg={}",
                month_start.isoformat(),
                result.errmsg,
            )
    except Exception:
        logger.exception(
            "月报分享链接推送异常（月报已生成，不影响结果）: month={}",
            month_start.isoformat(),
        )
        await db.rollback()


async def run_monthly_chat_analysis_report(ctx: TaskContext) -> None:
    """
    生成上一个自然月的聊天分析月报并推送分享链接。

    触发方式：``daily_chat_analysis_report`` 完成主体逻辑后，在运行日为每月 1 号时链式调用
    （保证"日报任务结束后执行"，月报必然包含上月最后一天数据）。本函数不注册独立 cron，
    避免与链式调用双跑；手动补跑走 ``scripts/run_chat_analysis_monthly.py``。

    定时口径固定 ``clear_existing=True``：生成前定向清除既有月报记录（仅 month 槽，不触碰
    当月日报）后重建。月报为整月一整份、不分时段、仅纯统计栏目（无 LLM 调用）。
    推送受 ``REPORT_SHARE_AUTO_PUSH`` 开关控制，推送失败仅记告警不影响生成结果。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    today = datetime.now(CST).date()
    # 上月首日：本月 1 号回退一天即为上月末日，再取其月首日
    month_start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    service = ChatAnalysisMonthlyService(ctx.db)
    outcome = await service.process_month(month_start, clear_existing=True)
    if outcome != "succeeded":
        logger.warning("月报生成未成功，跳过推送: month={}", month_start.isoformat())
        return
    if not settings.REPORT_SHARE_AUTO_PUSH:
        logger.info("月报分享链接推送跳过：REPORT_SHARE_AUTO_PUSH=false")
        return
    await push_monthly_report(ctx.db, month_start)
