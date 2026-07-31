#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: summary_task.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要定时批处理入口

from datetime import date, datetime, timedelta, timezone
from typing import Dict, List

from app.core.database import AsyncSessionLocal
from app.repositories.group_daily_chat_summary import GroupDailyChatSummaryRepository
from app.services.group_daily_chat_summary import GroupDailyChatSummaryService
from utils.logger_setup import logger


async def daily_chat_summary() -> None:
    """
    执行最近七天已完成采集记录的群日摘要补偿任务。
    :return: None
    :rtype: None
    """
    today = datetime.now(timezone(timedelta(hours=8))).date()
    collect_dates: List[date] = [today - timedelta(days=offset) for offset in range(1, 8)]
    async with AsyncSessionLocal() as db:
        repository = GroupDailyChatSummaryRepository(db)
        reclaimed = await repository.reclaim_stale_generating(datetime.now(timezone.utc) - timedelta(hours=2))
        if reclaimed:
            await db.commit()
        service = GroupDailyChatSummaryService(db)
        result: Dict[str, int] = await service.process_dates(collect_dates)
    logger.info(
        "群日摘要批处理完成: scanned=%s succeeded=%s skipped=%s failed=%s reclaimed=%s",
        result["scanned"],
        result["succeeded"],
        result["skipped"],
        result["failed"],
        reclaimed,
    )
