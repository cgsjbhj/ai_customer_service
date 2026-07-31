#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: departments.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 部门管理端点（全部 POST，受 get_current_user 保护）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.common import ApiResponse, success
from app.schemas.department import (
    DepartmentCreate,
    DepartmentDeleteRequest,
    DepartmentListRequest,
    DepartmentListResponse,
    DepartmentPublic,
    DepartmentUpdate,
)
from app.services import department_service

router = APIRouter(tags=["departments"])


@router.post("/departments/list")
async def list_departments(
    req: DepartmentListRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[DepartmentListResponse]:
    """
    部门分页列表。
    :param req: 列表请求
    :param db: 数据库 session
    :return: 部门分页数据
    :rtype: ApiResponse[DepartmentListResponse]
    """
    items, total = await department_service.list_departments(db, req.page, req.page_size, req.keyword, req.is_active)
    return success(
        data=DepartmentListResponse(
            items=[DepartmentPublic.model_validate(item) for item in items],
            page=req.page,
            page_size=req.page_size,
            total=total,
        )
    )


@router.post("/departments/create")
async def create_department(req: DepartmentCreate, db: AsyncSession = Depends(get_db)) -> ApiResponse[DepartmentPublic]:
    """
    新增部门。
    :param req: 创建请求
    :param db: 数据库 session
    :return: 新建部门
    :rtype: ApiResponse[DepartmentPublic]
    """
    department = await department_service.create_department(db, req)
    return success(DepartmentPublic.model_validate(department))


@router.post("/departments/update")
async def update_department(req: DepartmentUpdate, db: AsyncSession = Depends(get_db)) -> ApiResponse[DepartmentPublic]:
    """
    编辑部门。
    :param req: 更新请求（须含 id）
    :param db: 数据库 session
    :return: 更新后的部门
    :rtype: ApiResponse[DepartmentPublic]
    """
    department = await department_service.update_department(db, req.id, req)
    return success(DepartmentPublic.model_validate(department))


@router.post("/departments/delete")
async def delete_department(
    req: DepartmentDeleteRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[DepartmentPublic]:
    """
    逻辑删除部门；部门下仍有员工绑定时拒绝。
    :param req: 删除请求
    :param db: 数据库 session
    :return: 被删部门快照
    :rtype: ApiResponse[DepartmentPublic]
    """
    department = await department_service.delete_department(db, req.id)
    return success(DepartmentPublic.model_validate(department))
