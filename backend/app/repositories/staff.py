#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 员工 Repository — 唯一性查询、分页（连部门名）、按 wx_user_id 批量查询

from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.staff import Staff
from app.repositories.base import BaseRepository


class StaffRepository(BaseRepository[Staff]):
    """员工数据访问层。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=Staff, db=db)

    async def get_by_wx_user_id(self, wx_user_id: str) -> Optional[Staff]:
        """
        按企微 userid 查询有效员工（含已逻辑删除，便于唯一性校验）。
        :param wx_user_id: 企微 userid
        :return: 员工或 None
        :rtype: Optional[Staff]
        """
        result = await self.db.execute(select(Staff).where(Staff.wx_user_id == wx_user_id))
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        department_id: Optional[int] = None,
        is_active: Optional[bool] = None,
    ) -> Tuple[List[Tuple[Staff, Optional[str]]], int]:
        """
        分页查询有效员工（外连接部门取部门名），按 id 排序。
        :return: 元组列表 (员工, 部门名)；以及总数
        :rtype: Tuple[List[Tuple[Staff, Optional[str]]], int]
        """
        conditions = [Staff.is_deleted == 0]
        if keyword:
            kw = f"%{keyword}%"
            conditions.append(
                or_(
                    Staff.name.ilike(kw),
                    Staff.wx_user_id.ilike(kw),
                    Staff.employee_no.ilike(kw),
                )
            )
        if department_id is not None:
            conditions.append(Staff.department_id == department_id)
        if is_active is not None:
            conditions.append(Staff.is_active == is_active)
        total = (await self.db.execute(select(func.count()).select_from(Staff).where(*conditions))).scalar() or 0
        result = await self.db.execute(
            select(Staff, Department.name)
            .outerjoin(Department, Department.id == Staff.department_id)
            .where(*conditions)
            .order_by(Staff.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = [(row[0], row[1]) for row in result.all()]
        return rows, total

    async def map_active_by_wx_user_ids(self, wx_user_ids: List[str]) -> Dict[str, Staff]:
        """
        按 wx_user_id 批量查询在职且未删除员工，返回 userid -> Staff 映射。
        :param wx_user_ids: 企微 userid 列表
        :return: userid 到 Staff 的映射
        :rtype: Dict[str, Staff]
        """
        if not wx_user_ids:
            return {}
        result = await self.db.execute(
            select(Staff).where(
                Staff.wx_user_id.in_(wx_user_ids),
                Staff.is_deleted == 0,
                Staff.is_active.is_(True),
            )
        )
        return {staff.wx_user_id: staff for staff in result.scalars().all()}

    async def list_active_by_department_ids(self, department_ids: List[int]) -> List[Staff]:
        """
        按部门 ID 列表查询在职且未删除员工（部门绑定展开/成员预览用）。

        :param department_ids: 部门 ID 列表
        :type department_ids: List[int]
        :return: 在职员工列表（含 department_id 字段供分组）
        :rtype: List[Staff]
        """
        if not department_ids:
            return []
        result = await self.db.execute(
            select(Staff).where(
                Staff.department_id.in_(department_ids),
                Staff.is_deleted == 0,
                Staff.is_active.is_(True),
            )
        )
        return list(result.scalars().all())
