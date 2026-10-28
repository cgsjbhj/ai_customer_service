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

from app.services.reply_timeout_remind import route_and_push
from app.services.reply_timeout_state import ReplyTimeoutState
from app.services.system_config_service import SystemConfigService
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger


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

    now_ms = int(time.time() * 1000)
    turns = await ReplyTimeoutState().scan_timed_out(now_ms, config.threshold_seconds)
    if not turns:
        return

    summary = await route_and_push(ctx.db, turns, now_ms)
    logger.bind(threshold_seconds=config.threshold_seconds, **summary).info("超时提醒本轮完成")
