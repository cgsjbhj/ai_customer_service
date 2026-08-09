#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: summary_task.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要定时批处理入口

from datetime import date, datetime, timedelta, timezone
from typing import Dict, List

from app.repositories.group_daily_chat_summary import GroupDailyChatSummaryRepository
from app.services.group_daily_chat_summary import GroupDailyChatSummaryService
from scheduler.reclaim import reclaim_stale_generating
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger


@task(
    id="daily_chat_summary",
    name="每日群日聊天运营摘要",
    hour="3",
    minute="0",
)
async def daily_chat_summary(ctx: TaskContext) -> None:
    """
    执行最近七天已完成采集记录的群日摘要补偿任务。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    today = datetime.now(timezone(timedelta(hours=8))).date()
    collect_dates: List[date] = [today - timedelta(days=offset) for offset in range(1, 8)]
    reclaimed = await reclaim_stale_generating(ctx.db, GroupDailyChatSummaryRepository)
    service = GroupDailyChatSummaryService(ctx.db)
    result: Dict[str, int] = await service.process_dates(collect_dates)
    logger.info(
        "群日摘要批处理完成: scanned=%s succeeded=%s skipped=%s failed=%s reclaimed=%s",
        result["scanned"],
        result["succeeded"],
        result["skipped"],
        result["failed"],
        reclaimed,
    )
