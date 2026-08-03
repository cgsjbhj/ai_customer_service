#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: cleanup_expired_task.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 群聊记录 30 天过期清理任务 — 扫描过期 chat_record_days, 释放 image 消息引用的
#        file_record 引用计数, 归零后事务外调 cleanup_if_zero 物理删 COS 对象 + file_record 行
#        由 Asyncz 调度器按 cron 触发 (每日采集之后运行)
#        主流程:
#        1. threshold = today - retention_days
#        2. 扫描 collect_date < threshold 的过期行
#        3. 逐行: 收集 image msg 的 file_record_id 计数 → 逐引用 -1 (RETURNING) → 归零收集 → 物理删行 → commit
#        4. commit 之后 (事务外) 对归零 fid 调 cleanup_if_zero (COS 删除 + 物理删 file_record)
#        5. 单行失败 rollback 不中断, 外层 try/except/finally 兜底

from collections import Counter
from datetime import date, timedelta
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.file_record_service import cleanup_if_zero
from utils.logger_setup import logger


async def cleanup_expired_chat_records(retention_days: int = 30) -> None:
    """
    群聊记录 30 天过期清理任务 (Asyncz 入口)

    扫描 collect_date 早于 (today - retention_days) 的 chat_record_days 行:
    - 逐行新事务: 将 messages_json 中 image 消息引用的 file_record_id 逐引用 -1 (RETURNING 取新值),
      归零的 fid 收集到 zeroed_file_record_ids; 随后物理删该聊天记录行, 同事务 commit。
    - 事务 commit 之后 (事务外): 对归零 fid 调用 cleanup_if_zero 物理删 COS 对象 + file_record 行
      (严格遵循 cleanup_if_zero docstring 契约: COS 删除是网络 IO, 绝不能在 DB 事务内执行)。
    - 单行失败 rollback 不中断全量; 单条归零失败 rollback 不污染其他成功清理。

    :param retention_days: 保留天数, 默认 30 天
    :type retention_days: int
    :return: None
    :rtype: None
    """
    session: AsyncSession
    try:
        session = AsyncSessionLocal()
    except Exception:
        logger.exception("无法创建数据库 session, 跳过本次清理")
        return

    threshold = date.today() - timedelta(days=retention_days)

    try:
        chat_repo = ChatRecordRepository(session)
        file_repo = FileRecordRepository(session)

        rows = await chat_repo.list_expired_before(threshold)
        logger.info(f"群聊记录过期清理: threshold={threshold.isoformat()}, 扫描到 {len(rows)} 条过期行")

        zeroed_file_record_ids: List[int] = []
        cleaned_rows = 0

        for row in rows:
            try:
                messages = row.messages_json or []
                # 收集 image msg 的 file_record_id, 按 id 计数 (同 id 多次引用要多次释放)
                fid_counter: Counter = Counter(
                    m.get("file_record_id") for m in messages if m.get("msgtype") == "image" and m.get("file_record_id")
                )
                for fid, count in fid_counter.items():
                    for _ in range(count):
                        new_ref = await file_repo.decrement_ref_returning(fid)  # -1 RETURNING
                        if new_ref is not None and new_ref <= 0:
                            zeroed_file_record_ids.append(fid)
                await chat_repo.physical_delete_by_id(row.id)  # 物理删该 chat_record_days 行
                await session.commit()  # decrement + 物理删行 同事务落库
                cleaned_rows += 1
            except Exception:
                await session.rollback()
                logger.exception(f"清理过期行失败 id={row.id}")

        # commit 之后 (事务外) 归零清理 (仅 cleanup_if_zero 真删才计数, 避免日志虚高)
        cos_deleted = 0
        for fid in set(zeroed_file_record_ids):
            try:
                deleted = await cleanup_if_zero(session, fid)  # 事务外 COS 删除 + physical_delete
                await session.commit()  # 让 cleanup_if_zero 的 physical_delete/mark 生效
                if deleted:
                    cos_deleted += 1
            except Exception:
                await session.rollback()
                logger.exception(f"归零清理 file_record 失败 id={fid}")

        logger.info(
            f"群聊记录过期清理完成: 扫描 {len(rows)} 行, 清理 {cleaned_rows} 行, "
            f"归零删 COS {cos_deleted} 个 file_record"
        )
    except Exception:
        logger.exception("群聊记录过期清理任务异常终止")
    finally:
        await session.close()
