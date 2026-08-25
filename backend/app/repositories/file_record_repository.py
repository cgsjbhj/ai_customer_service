#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: file_record_repository.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产 (file_records) 数据访问层 — 纯 CRUD, 查询经 ActiveQuery 过滤逻辑删除

from datetime import datetime
from typing import List, Optional

from sqlalchemy import delete as sa_delete
from sqlalchemy import func
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.file_record import FileRecord
from app.repositories.base import BaseRepository


class FileRecordRepository(BaseRepository[FileRecord]):
    """文件资产数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(FileRecord, db)

    async def find_by_md5(self, md5: str) -> Optional[FileRecord]:
        """
        按文件 MD5 查询活跃记录 (经 ActiveQuery 过滤 is_deleted)

        :param md5: 文件级 MD5
        :type md5: str
        :return: 活跃记录, 不存在或已逻辑删除返回 None
        :rtype: Optional[FileRecord]
        """
        stmt = self.query.select().where(FileRecord.file_md5 == md5)
        result = await self.db.execute(stmt)
        return result.scalars().first()

    async def find_existing_by_md5s(self, md5s: List[str]) -> List[FileRecord]:
        """
        按一批文件 MD5 批量查询活跃记录 (经 ActiveQuery 过滤 is_deleted)

        供采集阶段事务外只读预检: 命中的 md5 跳过下载上传直接复用既有 file_record, 杜绝孤儿 COS 对象。
        空 md5s 直接返回空列表 (避免 IN () 空集查询)。

        :param md5s: 文件级 MD5 列表
        :type md5s: List[str]
        :return: 命中的活跃记录列表 (可能少于入参, 调用方按 file_md5 建映射)
        :rtype: List[FileRecord]
        """
        if not md5s:
            return []
        stmt = self.query.select().where(FileRecord.file_md5.in_(md5s))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, file_record_id: int) -> Optional[FileRecord]:
        """
        按主键查询活跃记录 (经 ActiveQuery 过滤 is_deleted)

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :return: 活跃记录, 不存在或已逻辑删除返回 None
        :rtype: Optional[FileRecord]
        """
        return await self.query.get_by_id(file_record_id)

    async def insert(self, **fields) -> FileRecord:
        """
        新建一行文件资产记录

        :param fields: FileRecord 模型字段键值对
        :type fields: dict
        :return: 刷新后的 FileRecord 实例
        :rtype: FileRecord
        """
        record = FileRecord(**fields)
        return await self.add(record)

    async def increment_ref(self, file_record_id: int, n: int) -> None:
        """
        ref_count 原子增加 n (UPDATE ... SET ref_count = ref_count + :n, 行锁)

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :param n: 增加数量 (导入实际新增 Knowledge 条数)
        :type n: int
        :return: None
        :rtype: None
        """
        stmt = sa_update(FileRecord).where(FileRecord.id == file_record_id).values(ref_count=FileRecord.ref_count + n)
        await self.db.execute(stmt)

    async def decrement_ref_returning(self, file_record_id: int) -> Optional[int]:
        """
        ref_count 减 1 并返回新值 (UPDATE ... RETURNING ref_count, 行锁)

        供删除知识事务在 commit 前拿到 -1 后的新值, 用于判断是否归零触发清理。
        CHECK (ref_count >= 0) 约束会在非法为负时抛错并回滚。

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :return: 减 1 后的新 ref_count; 记录不存在返回 None
        :rtype: Optional[int]
        """
        stmt = (
            sa_update(FileRecord)
            .where(FileRecord.id == file_record_id)
            .values(ref_count=FileRecord.ref_count - 1)
            .returning(FileRecord.ref_count)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_pending_delete(self, file_record_id: int) -> None:
        """
        标记待清理: pending_delete_at = now() (COS 删除失败时置位, 供 scheduler 兜底重试)

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :return: None
        :rtype: None
        """
        stmt = sa_update(FileRecord).where(FileRecord.id == file_record_id).values(pending_delete_at=func.now())
        await self.db.execute(stmt)

    async def clear_pending_delete(self, file_record_id: int) -> None:
        """
        清除待清理标记: pending_delete_at = NULL

        场景: ref_count 归零清理时 COS 删除失败 mark 了 pending, 之后该 file_record 又被
        复用 +N (ref_count>0), 此时 pending_delete_at 已无意义, 清除避免 scheduler 反复扫描重试。

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :return: None
        :rtype: None
        """
        stmt = sa_update(FileRecord).where(FileRecord.id == file_record_id).values(pending_delete_at=None)
        await self.db.execute(stmt)

    async def list_pending_cleanup(self, threshold: datetime) -> List[FileRecord]:
        """
        查询待清理记录: pending_delete_at IS NOT NULL 且早于阈值 (经 ActiveQuery 过滤 is_deleted)

        供 scheduler 定时任务扫描超时未清理的 file_record 做重试。

        :param threshold: 阈值时间, 早于该时刻的 pending_delete_at 视为超时待清理
        :type threshold: datetime
        :return: 待清理的活跃记录列表
        :rtype: List[FileRecord]
        """
        stmt = (
            self.query.select()
            .where(FileRecord.pending_delete_at.is_not(None))
            .where(FileRecord.pending_delete_at < threshold)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def list_expired_by_business_module(self, business_module: str, threshold: datetime) -> List[FileRecord]:
        """
        查询指定业务模块下创建时间早于阈值且仍有引用的活跃记录 (经 ActiveQuery 过滤 is_deleted)

        供报告分享过期清理定时任务扫描到期 file_record 做递减 + 归零清理。
        仅取 ref_count > 0 的记录, 避免对已归零记录重复递减触发 CHECK 约束。

        :param business_module: 业务模块名 (如 chat-analysis-report)
        :type business_module: str
        :param threshold: 阈值时间, 早于该时刻创建的记录视为过期
        :type threshold: datetime
        :return: 过期且仍有引用的活跃记录列表
        :rtype: List[FileRecord]
        """
        stmt = (
            self.query.select()
            .where(FileRecord.business_module == business_module)
            .where(FileRecord.ref_count > 0)
            .where(FileRecord.created_at < threshold)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def physical_delete(self, file_record_id: int) -> None:
        """
        按主键物理删除 (DELETE 行, 破例不走逻辑删除)

        FileRecord 经用户批准破例物理删除 (见 design Decision 6), 故提供本方法
        绕过 Base 的逻辑删 delete_by_id。归零清理成功删 COS 后调用本方法删除行。

        :param file_record_id: 文件资产主键
        :type file_record_id: int
        :return: None
        :rtype: None
        """
        stmt = sa_delete(FileRecord).where(FileRecord.id == file_record_id)
        await self.db.execute(stmt)
