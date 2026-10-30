#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 员工管理端点（全部 POST，受 get_current_user 保护）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.common import ApiResponse, success
from app.schemas.staff import (
    StaffCreate,
    StaffDeleteRequest,
    StaffListRequest,
    StaffListResponse,
    StaffPublic,
    StaffUpdate,
)
from app.services import staff_service

router = APIRouter(tags=["staff"])


@router.post("/staff/list")
async def list_staff(req: StaffListRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[StaffListResponse]:
    """
    员工分页列表（含部门名）。
    :param req: 列表请求
    :param db: 数据库 session
    :return: 员工分页数据
    :rtype: ApiResponse[StaffListResponse]
    """
    rows, total = await staff_service.list_staff(
        db, req.page, req.page_size, req.keyword, req.department_id, req.is_active
    )
    items = []
    for staff, department_name in rows:
        item = StaffPublic.model_validate(staff)
        item.department_name = department_name
        items.append(item)
    return success(data=StaffListResponse(items=items, page=req.page, page_size=req.page_size, total=total))


@router.post("/staff/create")
async def create_staff(req: StaffCreate, db: AsyncSession = Depends(get_db)) -> ApiResponse[StaffPublic]:
    """
    新增员工。
    :param req: 创建请求
    :param db: 数据库 session
    :return: 新建员工
    :rtype: ApiResponse[StaffPublic]
    """
    staff = await staff_service.create_staff(db, req)
    return success(StaffPublic.model_validate(staff))


@router.post("/staff/update")
async def update_staff(req: StaffUpdate, db: AsyncSession = Depends(get_db)) -> ApiResponse[StaffPublic]:
    """
    编辑员工。
    :param req: 更新请求（须含 id）
    :param db: 数据库 session
    :return: 更新后的员工
    :rtype: ApiResponse[StaffPublic]
    """
    staff = await staff_service.update_staff(db, req.id, req)
    return success(StaffPublic.model_validate(staff))


@router.post("/staff/delete")
async def delete_staff(req: StaffDeleteRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[StaffPublic]:
    """
    逻辑删除员工。
    :param req: 删除请求
    :param db: 数据库 session
    :return: 被删员工快照
    :rtype: ApiResponse[StaffPublic]
    """
    staff = await staff_service.delete_staff(db, req.id)
    return success(StaffPublic.model_validate(staff))


@router.post("/staff/directory-sync")
async def directory_sync(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """
    一键同步企微通讯录：注册缺失员工 + 通讯录已消失的（通讯录同步来源）员工标记离职。

    :param db: 数据库 session
    :type db: AsyncSession
    :return: 同步摘要 {directory_total, added, deactivated, staff_total, ...}
    :rtype: ApiResponse[dict]
    """
    from app.services.staff_directory_sync import sync_directory

    summary = await sync_directory(db)
    await db.commit()
    return success(summary)
