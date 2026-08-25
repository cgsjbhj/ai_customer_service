#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: share_cleanup_task.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 报告分享文件过期清理任务 — 每日凌晨（报告批处理后）扫描到期的分享 file_record，
#        递减引用并在事务外物理清理 COS 对象与资产行，与 Redis token 30 天 TTL 同步到期

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.repositories.file_record_repository import FileRecordRepository
from app.services.file_record_service import cleanup_if_zero
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger

# 与 DB 会话时区对齐: engine connect_args 设置 TimeZone=Asia/Shanghai, 即 UTC+8 (无夏令时)
_TZ_CN = timezone(timedelta(hours=8))

_SHARE_BUSINESS_MODULE = "chat-analysis-report"


@task(
    id="daily_chat_report_share_cleanup",
    name="报告分享文件过期清理",
    hour="4",
    minute="0",
)
async def daily_chat_report_share_cleanup(ctx: TaskContext) -> None:
    """
    报告分享过期清理：扫描 business_module=chat-analysis-report 且创建时间超过
    REPORT_SHARE_TOKEN_TTL_DAYS 的 file_record，逐条递减引用（事务内 commit）→
    cleanup_if_zero（事务外删 COS 对象 + 物理删行）。单条失败 rollback 不中断。

    :param ctx: 任务运行上下文（含 db）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    threshold = datetime.now(_TZ_CN) - timedelta(days=settings.REPORT_SHARE_TOKEN_TTL_DAYS)

    db = ctx.db
    repo = FileRecordRepository(db)
    expired = await repo.list_expired_by_business_module(_SHARE_BUSINESS_MODULE, threshold)
    logger.info("报告分享过期清理: 扫描到 {} 条到期记录", len(expired))

    ok_count = 0
    for record in expired:
        try:
            await repo.decrement_ref_returning(record.id)
            await db.commit()
            deleted = await cleanup_if_zero(db, record.id)
            if deleted:
                ok_count += 1
        except Exception:
            logger.exception("报告分享过期清理单条失败: file_record_id={}", record.id)
            await db.rollback()

    logger.info("报告分享过期清理完成: 共处理 {} 条, 成功 {} 条", len(expired), ok_count)
