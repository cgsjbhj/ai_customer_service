#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/reclaim.py
# @Author: 万思磊
# @Date: 2026/8/6
# @Desc: 定时任务回收僵死 generating 记录的公共逻辑（report / summary 复用）

from datetime import datetime, timedelta, timezone
from typing import Any, Type

from sqlalchemy.ext.asyncio import AsyncSession


async def reclaim_stale_generating(db: AsyncSession, repo_cls: Type[Any], stale_after_hours: int = 2) -> int:
    """
    回收指定 repository 的僵死 generating 记录（创建超 stale_after_hours 小时仍处于 generating）。

    :param db: AsyncSession
    :param repo_cls: repository 类（需提供 reclaim_stale_generating(threshold_dt) 方法）
    :param stale_after_hours: 视为僵死的小时阈值，默认 2
    :return: 回收条数
    :rtype: int
    """
    repo = repo_cls(db)
    threshold = datetime.now(timezone.utc) - timedelta(hours=stale_after_hours)
    reclaimed = await repo.reclaim_stale_generating(threshold)
    if reclaimed:
        await db.commit()
    return int(reclaimed)
