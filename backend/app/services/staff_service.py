#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff_service.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 员工管理业务逻辑（列表/新增/编辑/删除）

from typing import Dict, List, Optional, Tuple

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.department import Department
from app.models.staff import Staff
from app.repositories.staff import StaffRepository
from app.schemas.staff import StaffCreate, StaffUpdate


def _staff_not_found() -> AppException:
    """构造员工不存在的业务异常。"""
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="员工不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def _ensure_department_active(db: AsyncSession, department_id: Optional[int]) -> None:
    """
    校验部门存在且未删除、未停用。
    :param db: 数据库 session
    :param department_id: 部门 ID，None 跳过
    :raises AppException: 部门不存在或已停用
    """
    if department_id is None:
        return
    result = await db.execute(
        select(Department).where(
            Department.id == department_id,
            Department.is_deleted == 0,
        )
    )
    department = result.scalar_one_or_none()
    if department is None or not department.is_active:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="部门不存在或已停用",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


async def list_staff(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
    department_id: Optional[int] = None,
    is_active: Optional[bool] = None,
) -> Tuple[List[Tuple[Staff, Optional[str]]], int]:
    """
    分页查询员工（含部门名）。
    :return: (员工元组列表 (Staff, 部门名), 总数)
    """
    return await StaffRepository(db).list_paginated(page, page_size, keyword, department_id, is_active)


async def create_staff(db: AsyncSession, req: StaffCreate) -> Staff:
    """
    新增员工；wx_user_id 冲突（含逻辑删除）时返回业务错误。
    :param db: 数据库 session
    :param req: 创建请求
    :return: 新建员工
    :rtype: Staff
    :raises AppException: wx_user_id 已存在/部门无效
    """
    await _ensure_department_active(db, req.department_id)
    repo = StaffRepository(db)
    if await repo.get_by_wx_user_id(req.wx_user_id) is not None:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="企微 userid 已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    staff = Staff(
        wx_user_id=req.wx_user_id,
        name=req.name,
        department_id=req.department_id,
        is_active=req.is_active if req.is_active is not None else True,
        employee_no=req.employee_no,
        joined_at=req.joined_at,
        remark=req.remark,
    )
    staff = await repo.add(staff)
    await db.commit()
    return staff


async def update_staff(db: AsyncSession, staff_id: int, req: StaffUpdate) -> Staff:
    """
    编辑员工；改 wx_user_id 时排除自身的唯一性检查。
    :raises AppException: 员工不存在/wx_user_id 已存在/部门无效
    """
    await _ensure_department_active(db, req.department_id)
    repo = StaffRepository(db)
    staff = await repo.get_by_id(staff_id)
    if staff is None:
        raise _staff_not_found()
    data = req.model_dump(exclude_unset=True)
    if "wx_user_id" in data and data["wx_user_id"] is not None:
        existing = await repo.get_by_wx_user_id(data["wx_user_id"])
        if existing is not None and existing.id != staff_id:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="企微 userid 已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    for key, value in data.items():
        setattr(staff, key, value)
    staff = await repo.update(staff)
    await db.commit()
    return staff


async def delete_staff(db: AsyncSession, staff_id: int) -> Staff:
    """
    逻辑删除员工。
    :raises AppException: 员工不存在
    """
    repo = StaffRepository(db)
    staff = await repo.get_by_id(staff_id)
    if staff is None:
        raise _staff_not_found()
    await repo.delete(staff)
    await db.commit()
    return staff


async def map_active_by_wx_user_ids(db: AsyncSession, wx_user_ids: List[str]) -> Dict[str, Staff]:
    """
    按 wx_user_id 批量查询在职员工映射，供报告生成时识别员工用。
    """
    return await StaffRepository(db).map_active_by_wx_user_ids(wx_user_ids)
