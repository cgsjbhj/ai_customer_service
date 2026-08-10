#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/file_cleanup/cleanup_task.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产归零兜底清理任务 — 扫描超时未清理的 file_record, 复用 cleanup_if_zero 重试
#        由 Asyncz 调度器按 interval 触发 (默认每 5 分钟), 经 @task 装饰器注册到调度器
#        主流程:
#        1. 计算 threshold = now - KNOWLEDGE_CLEANUP_PENDING_TIMEOUT_MINUTES (与 DB 会话时区对齐)
#        2. 查 pending_delete_at 早于阈值且未逻辑删除的记录
#        3. 逐条复用 cleanup_if_zero (锁内双检 + COS 删除 + 物理删行 / mark_pending)
#        4. 每条独立 commit; 单条失败 rollback 不中断, 不连累已成功清理的记录
#        5. DB session 由 runner 注入 (ctx.db); 任务级异常由 runner 统一捕获记日志

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.repositories.file_record_repository import FileRecordRepository
from app.services.file_record_service import cleanup_if_zero
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger

# 与 DB 会话时区对齐: engine connect_args 设置 TimeZone=Asia/Shanghai, 即 UTC+8 (无夏令时)
_TZ_CN = timezone(timedelta(hours=8))


@task(
    id="cleanup_pending_file_records",
    name="知识库文件资产归零兜底清理",
    trigger="interval",
    minutes=settings.KNOWLEDGE_CLEANUP_INTERVAL_MINUTES,
)
async def cleanup_pending_file_records(ctx: TaskContext) -> None:
    """
    文件资产归零兜底清理任务 (Asyncz 入口)

    扫描 pending_delete_at 超过阈值的 file_record, 逐条复用 cleanup_if_zero 重试:
    COS 删除成功 → 物理删 file_record 行; 再次失败 → 重新 mark_pending_delete 等下一轮。
    单条失败只记录不中断; 每条独立提交事务 (而非循环外统一 commit), 避免 COS 删除不可逆时,
    中间失败 rollback 连累已成功清理的记录, 留下"对象已删/行还在"的孤儿。

    DB session 由 runner 注入 (ctx.db); 触发周期与超时阈值见 config.KNOWLEDGE_CLEANUP_*。

    :param ctx: 任务运行上下文 (含 db)
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    threshold = datetime.now(_TZ_CN) - timedelta(minutes=settings.KNOWLEDGE_CLEANUP_PENDING_TIMEOUT_MINUTES)

    # DB session 由 runner 注入 (ctx.db); cleanup_if_zero 内部独立 commit, 单条失败 rollback 不中断
    db = ctx.db
    pending = await FileRecordRepository(db).list_pending_cleanup(threshold)
    logger.info(f"文件资产兜底清理: 扫描到 {len(pending)} 条待清理记录")

    ok_count = 0
    for record in pending:
        try:
            deleted = await cleanup_if_zero(db, record.id)
            # cleanup_if_zero 内部独立 commit (fix-cos-cleanup-orphan D3);
            # 仅真删 (COS 对象 + file_record 行) 才计成功
            if deleted:
                ok_count += 1
        except Exception:
            logger.exception(f"文件资产兜底清理单条失败: file_record_id={record.id}")
            # 回滚该条失败事务 (PG aborted 状态), 后续记录在新事务继续处理
            await db.rollback()

    logger.info(f"文件资产兜底清理完成: 共处理 {len(pending)} 条, 成功 {ok_count} 条")
