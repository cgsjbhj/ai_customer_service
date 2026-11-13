#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: sync_task.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定自动维护定时任务 — 02:30 全量比对（review 产提案 / auto 直改留痕, 排在 01:05
#        群名回流之后保证主数据保真）；02:35 摘要推送管理员（查库统计, 不重跑比对）。

from datetime import datetime, timedelta, timezone
from typing import Dict

from sqlalchemy import func, select

from app.models.binding_change_proposal import BindingChangeProposal
from app.models.room import Room
from app.services.binding_sync import BindingSyncService, detect_unknown_codes
from app.services.report_push_service import push_report_markdown
from app.services.system_config_service import SystemConfigService
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))


@task(
    id="binding_sync_check",
    name="绑定自动维护全量比对",
    hour="2",
    minute="30",
    needs_db=True,
)
async def binding_sync_check(ctx: TaskContext) -> None:
    """
    每日 02:30 按当前生效规则全量比对群绑定（mode=off 空转；review 产待审提案；auto 直改留痕）。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    summary = await BindingSyncService(ctx.db).sync_all()
    await (
        ctx.db.commit()
    )  # runner 的 async with 只 close 不提交, 不 commit 则提案整轮回滚（2026-11-13 生产事故：10-30 后夜间比对零产出）
    loggable = {k: v for k, v in summary.items() if k != "unknown"}
    logger.bind(**loggable).info("绑定全量比对完成")


async def _count(db, *conditions) -> int:
    """
    统计提案表满足条件的行数。

    :param db: 数据库会话
    :param conditions: WHERE 条件
    :return: 行数
    :rtype: int
    """
    result = await db.execute(select(func.count()).select_from(BindingChangeProposal).where(*conditions))
    return int(result.scalar() or 0)


@task(
    id="binding_sync_digest",
    name="绑定维护摘要推送",
    hour="2",
    minute="35",
    needs_db=True,
)
async def binding_sync_digest(ctx: TaskContext) -> None:
    """
    每日 02:35 推送绑定维护摘要（待审数 + 今日 auto 应用数 + 未知代号清单）给报告推送接收人；
    无任何动态时不打扰。统计查库（不重跑比对, 提案幂等但计数会重复）。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    pending = await _count(ctx.db, BindingChangeProposal.status == "pending", BindingChangeProposal.is_deleted == 0)
    today_start = datetime.now(CST).replace(hour=0, minute=0, second=0, microsecond=0)
    auto_today = await _count(
        ctx.db,
        BindingChangeProposal.status == "approved",
        BindingChangeProposal.source == "auto",
        BindingChangeProposal.decided_at >= today_start,
    )
    unknown: Dict[str, int] = {}
    rules = await SystemConfigService(ctx.db).get_value("binding_sync.rules", None)
    from app.services.binding_sync import DEFAULT_RULES

    effective_rules = rules if isinstance(rules, list) and rules else DEFAULT_RULES
    for (room_name,) in (await ctx.db.execute(select(Room.room_name))).all():
        for code in detect_unknown_codes(room_name or "", effective_rules):
            unknown[code] = unknown.get(code, 0) + 1
    if pending == 0 and auto_today == 0 and not unknown:
        logger.info("绑定维护摘要跳过：无动态")
        return
    lines = ["**绑定维护摘要**"]
    if pending:
        lines.append(f"- 待审提案：{pending} 条（请到「绑定变更审核」页处理）")
    if auto_today:
        lines.append(f"- 今日自动应用：{auto_today} 条")
    if unknown:
        top = sorted(unknown.items(), key=lambda kv: -kv[1])[:10]
        detail = "、".join(f"（{k}）×{v}" for k, v in top)
        lines.append(f"- 未知代号（可到控制中心补规则）：{detail}")
    await push_report_markdown(ctx.db, "\n".join(lines), label="绑定维护摘要")
