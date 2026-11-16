#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scan_task.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时回复提醒扫描任务 — 每分钟一轮：读动态配置（开关/阈值, 改完即生效）→
#        原子扫描超时未提醒回合 → 绑定路由 + 按人聚合一条企微应用推送。
#        开关默认关闭（上线安全）; 扫描取出与置已提醒在同一 Lua 内原子完成（同回合只提醒一次）。

import time
from typing import Dict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.staff import Staff
from app.services.reply_timeout_remind import route_and_push_v2
from app.services.reply_timeout_state import ReplyTimeoutStateV2
from app.services.system_config_service import SystemConfigService
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger


async def _load_staff_name_by_wx(db: AsyncSession) -> Dict[str, str]:
    """
    在职员工 wx→姓名映射（事件快照 staff_name 用, 单查询全量）。

    :param db: 数据库会话
    :type db: AsyncSession
    :return: {wx_user_id: name}
    :rtype: Dict[str, str]
    """
    rows = (await db.execute(select(Staff.wx_user_id, Staff.name).where(Staff.is_active, Staff.is_deleted == 0))).all()
    return dict(rows)


@task(
    id="reply_timeout_scan",
    name="超时回复提醒扫描",
    trigger="interval",
    minutes=1,
    needs_db=True,
)
async def reply_timeout_scan(ctx: TaskContext) -> None:
    """
    每分钟扫描超时回合并推送提醒（仅读库, 无写库; 开关关闭时空转返回）。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    config = await SystemConfigService(ctx.db).get_reply_timeout_config()
    if not config.enabled:
        logger.debug("超时提醒开关关闭, 本轮空转")
        return

    rules, _ = await SystemConfigService(ctx.db).get_timeout_rules()
    from app.services.reply_timeout_rules import min_threshold_ms as _calc_min

    min_ms = _calc_min({}, config.threshold_seconds)
    for rule in rules:
        threshold = rule.get("threshold_seconds")
        if isinstance(threshold, int) and not isinstance(threshold, bool):
            min_ms = min(min_ms, threshold * 1000)

    now_ms = int(time.time() * 1000)
    turns = await ReplyTimeoutStateV2().scan_timed_out_v2(now_ms, min_ms)
    if not turns:
        return

    admin_config = await SystemConfigService(ctx.db).get_admin_group_config()
    staff_name_by_wx = await _load_staff_name_by_wx(ctx.db)
    summary = await route_and_push_v2(
        ctx.db,
        turns,
        now_ms,
        rules,
        config.threshold_seconds,
        admin_config=admin_config,
        staff_name_by_wx=staff_name_by_wx,
    )
    await ctx.db.commit()
    logger.bind(threshold_seconds=config.threshold_seconds, **summary).info("超时提醒本轮完成(v2)")
