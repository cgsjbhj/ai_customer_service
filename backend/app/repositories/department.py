#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: department.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 部门 Repository — 含逻辑删除的唯一性查询与分页

from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.staff import Staff
from app.repositories.base import BaseRepository


class DepartmentRepository(BaseRepository[Department]):
    """部门数据访问层。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=Department, db=db)

    async def get_by_name(self, name: str) -> Optional[Department]:
        """
        按名称查询有效部门（含已逻辑删除，便于唯一性校验）。
        :param name: 部门名称
        :return: 部门或 None
        :rtype: Optional[Department]
        """
        result = await self.db.execute(select(Department).where(Department.name == name))
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Tuple[List[Department], int]:
        """
        分页查询有效部门，按 sort_order、id 排序。
        :param page: 页码
        :param page_size: 每页条数
        :param keyword: 关键字（名称/代码）
        :param is_active: 启停过滤
        :return: (部门列表, 总数)
        :rtype: Tuple[List[Department], int]
        """
        conditions = [Department.is_deleted == 0]
        if keyword:
            kw = f"%{keyword}%"
            conditions.append(or_(Department.name.ilike(kw), Department.code.ilike(kw)))
        if is_active is not None:
            conditions.append(Department.is_active == is_active)
        total = (await self.db.execute(select(func.count()).select_from(Department).where(*conditions))).scalar() or 0
        result = await self.db.execute(
            select(Department)
            .where(*conditions)
            .order_by(Department.sort_order.asc(), Department.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), total

    async def list_active(self) -> List[Department]:
        """返回所有启用且未删除的部门，按 sort_order 排序。"""
        result = await self.db.execute(
            select(Department)
            .where(Department.is_deleted == 0, Department.is_active.is_(True))
            .order_by(Department.sort_order.asc(), Department.id.asc())
        )
        return list(result.scalars().all())

    async def map_names_by_ids(self, department_ids: List[int]) -> Dict[int, str]:
        """
        批量查询部门 id → 名称映射。
        :param department_ids: 部门 ID 列表
        :return: id → name 映射
        :rtype: Dict[int, str]
        """
        if not department_ids:
            return {}
        result = await self.db.execute(select(Department.id, Department.name).where(Department.id.in_(department_ids)))
        return {row[0]: row[1] for row in result.all()}

    async def count_active_staff(self, department_id: int) -> int:
        """
        统计部门下未删除的员工数（含在职/离职），用于删除约束检查。
        :param department_id: 部门 ID
        :return: 员工数
        :rtype: int
        """
        result = await self.db.execute(
            select(func.count()).select_from(Staff).where(Staff.department_id == department_id, Staff.is_deleted == 0)
        )
        return int(result.scalar() or 0)
