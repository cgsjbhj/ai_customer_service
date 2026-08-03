#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: file_record_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产业务编排 — ref_count 归零双检清理 (物理删 COS 对象 + 物理删 file_record 行)

from typing import Optional

from qcloud_cos import CosClientError, CosServiceError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis_client
from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger


async def cleanup_if_zero(db: AsyncSession, file_record_id: int) -> bool:
    """
    ref_count 归零清理: 锁内双检后物理删 COS 对象 + 物理删 file_record 行

    调用时机: 删除 Knowledge 使 ref_count 减至 <=0, 且在 DB 事务 commit 之后 (事务外)。
    COS 删除是网络 IO, 不能在 DB 事务内执行。

    流程 (设计 Decision 6):
    1. 查活跃 file_record 拿 md5/当前 ref_count/file_key; 查不到返回 False
    2. ref_count > 0 返回 False (无锁快路径)
    3. 抢 lock:file_md5:{md5}; 失败 mark_pending 返回 False (由 cleanup_task 兜底重试)
    4. 双检: 锁内再次 SELECT ref_count; 仍 <=0 才真删, 否则放弃返回 False (防 TOCTOU 误删)
    5. DB 物理删 + 独立 commit → COS 删; COS 删失败记日志返回 False (DB 行已不可逆, 对象残留由 lifecycle 兜底)

    :param db: 数据库 session
    :type db: AsyncSession
    :param file_record_id: 文件资产主键
    :type file_record_id: int
    :return: True 表示已物理删 COS 对象 + file_record 行;
        False 表示未删 (查不到 / ref>0 / 抢锁失败 mark_pending / 双检放弃 / COS 失败返回 False 对象残留)
    :rtype: bool
    """
    repo = FileRecordRepository(db)

    # 第一次检查 (无锁快路径)
    record: Optional[FileRecord] = await repo.get_by_id(file_record_id)
    if record is None:
        return False
    if record.ref_count > 0:
        # ref_count>0: 文件仍在使用。若此前归零清理失败 mark 过 pending_delete_at,
        # 清除残留标记避免 scheduler 反复扫描重试 (此时 COS 对象仍在, 不该清理)
        if record.pending_delete_at is not None:
            await repo.clear_pending_delete(file_record_id)
        return False

    # 抢 md5 锁 → 双检 → COS 删除 + 物理删行; 上下文管理器自动释放锁
    redis_client = await get_redis_client(0)
    async with redis_client.lock(f"lock:file_md5:{record.file_md5}") as token:
        if token is None:
            # 抢锁失败 (同 md5 并发导入/清理进行中): mark_pending 让 cleanup_task 兜底任务
            # 5min 后重试, 避免低频 md5 的 ref_count=0 行因一次性调用方 (如 delete_knowledge)
            # 不重试而长期泄漏 (锁冲突是暂态, 下轮基本能抢到锁)
            await repo.mark_pending_delete(file_record_id)
            return False
        try:
            # 双检: 抢锁后再 SELECT 确认, 防间隙期有人复用 +N
            fresh: Optional[FileRecord] = await repo.get_by_id(file_record_id)
            if fresh is None or fresh.ref_count > 0:
                return False
            # DB 物理删 + 独立 commit, 再 COS 删 (fix-cos-cleanup-orphan Decision 1):
            # 先确认本地干净再做远程操作, 减少 "远端成功/本地失败" 的不对称窗口
            file_key = record.file_key
            await repo.physical_delete(file_record_id)
            await db.commit()
            await get_cos_uploader().delete_object(file_key)
            return True
        except (CosClientError, CosServiceError):
            # COS 删除失败: DB 行已 commit 不可逆, 对象残留; 记录日志供对账 (COS lifecycle 兜底)
            logger.error(f"COS 删除失败 (对象残留): file_key={file_key}, file_record_id={file_record_id}")
            return False
