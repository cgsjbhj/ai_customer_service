#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库数据访问层 (CRUD + 游标分页 + 物理删除)

from typing import List, Optional, Tuple

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import Knowledge
from app.repositories.base import BaseRepository


class KnowledgeRepository(BaseRepository[Knowledge]):
    """知识库数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Knowledge, db)

    async def get_active_by_id(self, id_: int) -> Optional[Knowledge]:
        """
        按主键查询 (不过滤 is_deleted, 因为知识库使用物理删除)
        :param id_: 主键
        :type id_: int
        :return: Knowledge 实例或 None
        :rtype: Optional[Knowledge]
        """
        stmt = select(Knowledge).where(Knowledge.id == id_)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def physical_delete(self, id_: int) -> None:
        """
        物理删除知识记录
        :param id_: 主键
        :type id_: int
        :return: None
        :rtype: None
        """
        stmt = sa_delete(Knowledge).where(Knowledge.id == id_)
        await self.db.execute(stmt)

    async def cursor_list(
        self,
        cursor: Optional[int] = None,
        page_size: int = 20,
        uploader: Optional[str] = None,
        business_module: Optional[str] = None,
        status: Optional[int] = None,
        keyword: Optional[str] = None,
    ) -> Tuple[List[Knowledge], Optional[int]]:
        """
        游标分页查询知识列表
        :param cursor: 上一页最后一条的 id, None 表示第一页
        :param page_size: 每页条数
        :param uploader: 上传人过滤
        :param business_module: 业务模块名过滤
        :param status: 状态过滤
        :param keyword: 原始文本搜索关键字
        :return: (当前页记录列表, 下一页游标)
        """
        base_stmt = select(Knowledge)

        # 条件过滤
        conditions = []
        if cursor is not None:
            conditions.append(Knowledge.id < cursor)
        if uploader:
            conditions.append(Knowledge.uploader == uploader)
        if business_module:
            conditions.append(Knowledge.business_module == business_module)
        if status is not None:
            conditions.append(Knowledge.status == status)
        if keyword:
            conditions.append(Knowledge.original_text.ilike(f"%{keyword}%"))

        if conditions:
            base_stmt = base_stmt.where(*conditions)

        base_stmt = base_stmt.order_by(Knowledge.id.desc()).limit(page_size + 1)

        result = await self.db.execute(base_stmt)
        rows = list(result.scalars().all())

        # 判断是否还有下一页
        has_more = len(rows) > page_size
        items = rows[:page_size]
        next_cursor = items[-1].id if has_more else None

        return items, next_cursor

    async def count_by_md5(self, content_md5: str) -> int:
        """
        统计相同 MD5 的记录数 (用于导入去重)
        :param content_md5: MD5 值
        :type content_md5: str
        :return: 数量
        :rtype: int
        """
        stmt = select(func.count()).select_from(Knowledge).where(Knowledge.content_md5 == content_md5)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def exists_by_md5(self, content_md5: str, exclude_id: Optional[int] = None) -> bool:
        """
        判断相同 MD5 的记录是否存在 (存在性查重, LIMIT 1 语义, 只取存在性不做计数)
        :param content_md5: MD5 值
        :type content_md5: str
        :param exclude_id: 需排除的主键 (编辑场景排除自身, 与自身既有指纹相同不算重复)
        :type exclude_id: Optional[int]
        :return: 存在返回 True, 不存在返回 False
        :rtype: bool
        """
        stmt = select(Knowledge.id).where(Knowledge.content_md5 == content_md5)
        if exclude_id is not None:
            stmt = stmt.where(Knowledge.id != exclude_id)
        result = await self.db.execute(stmt.limit(1))
        return result.scalar_one_or_none() is not None

    async def batch_get_active_by_ids(self, ids: List[int]) -> List[Knowledge]:
        """
        按主键批量查询 (不过滤 is_deleted, 因为知识库使用物理删除)

        :param ids: 主键列表
        :type ids: List[int]
        :return: Knowledge 实例列表
        :rtype: List[Knowledge]
        """
        stmt = select(Knowledge).where(Knowledge.id.in_(ids))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def increment_recall(self, ids: List[int]) -> None:
        """
        批量递增知识库的召回次数 (物理删除, 不过滤 is_deleted)

        :param ids: 主键列表
        :type ids: List[int]
        :return: None
        :rtype: None
        """
        if not ids:
            return
        stmt = sa_update(Knowledge).where(Knowledge.id.in_(ids)).values(recall_count=Knowledge.recall_count + 1)
        await self.db.execute(stmt)
