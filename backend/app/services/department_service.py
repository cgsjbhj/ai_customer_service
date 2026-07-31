#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: department_service.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 部门管理业务逻辑（列表/新增/编辑/删除）

from typing import List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.department import Department
from app.repositories.department import DepartmentRepository
from app.schemas.department import DepartmentCreate, DepartmentUpdate


def _department_not_found() -> AppException:
    """构造部门不存在的业务异常。"""
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="部门不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def list_departments(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
    is_active: Optional[bool] = None,
) -> Tuple[List[Department], int]:
    """
    分页查询部门。
    :param db: 数据库 session
    :param page: 页码
    :param page_size: 每页条数
    :param keyword: 关键字（可选）
    :param is_active: 启停过滤（可选）
    :return: (部门列表, 总数)
    :rtype: Tuple[List[Department], int]
    """
    return await DepartmentRepository(db).list_paginated(page, page_size, keyword, is_active)


async def create_department(db: AsyncSession, req: DepartmentCreate) -> Department:
    """
    新增部门，名称冲突（含逻辑删除）时返回业务错误。
    :param db: 数据库 session
    :param req: 创建请求
    :return: 新建部门
    :rtype: Department
    :raises AppException: 名称已存在
    """
    repo = DepartmentRepository(db)
    if await repo.get_by_name(req.name) is not None:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="部门名称已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    department = Department(
        name=req.name,
        code=req.code,
        sort_order=req.sort_order,
        is_active=req.is_active if req.is_active is not None else True,
    )
    department = await repo.add(department)
    await db.commit()
    return department


async def update_department(db: AsyncSession, department_id: int, req: DepartmentUpdate) -> Department:
    """
    编辑部门；改名时排除自身的名称冲突检查。
    :param db: 数据库 session
    :param department_id: 部门 id
    :param req: 更新请求
    :return: 更新后的部门
    :rtype: Department
    :raises AppException: 部门不存在/名称已存在
    """
    repo = DepartmentRepository(db)
    department = await repo.get_by_id(department_id)
    if department is None:
        raise _department_not_found()
    data = req.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        existing = await repo.get_by_name(data["name"])
        if existing is not None and existing.id != department_id:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="部门名称已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    for key, value in data.items():
        setattr(department, key, value)
    department = await repo.update(department)
    await db.commit()
    return department


async def delete_department(db: AsyncSession, department_id: int) -> Department:
    """
    逻辑删除部门；若部门下仍有未删除员工绑定，拒绝删除（ON DELETE RESTRICT 语义）。
    :param db: 数据库 session
    :param department_id: 部门 id
    :return: 被删部门快照
    :rtype: Department
    :raises AppException: 部门不存在/仍有员工绑定
    """
    repo = DepartmentRepository(db)
    department = await repo.get_by_id(department_id)
    if department is None:
        raise _department_not_found()
    staff_count = await repo.count_active_staff(department_id)
    if staff_count > 0:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="部门下仍有员工绑定，无法删除",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    await repo.delete(department)
    await db.commit()
    return department
