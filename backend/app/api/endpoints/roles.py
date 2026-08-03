#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: roles.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 角色管理端点 (列表/新增/编辑/删除), 全部受 get_current_user 保护

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.common import (
    ApiResponse,
    PageMeta,
    PageResponse,
    PaginationParams,
    success,
)
from app.schemas.role import RoleCreate, RolePublic, RoleUpdate
from app.services import role_service

router = APIRouter(tags=["roles"])


@router.get("/roles", response_model=PageResponse[RolePublic])
async def list_roles(
    params: PaginationParams = Depends(),
    keyword: Optional[str] = Query(default=None, description="关键字 (名称/编码)"),
    db: AsyncSession = Depends(get_db),
) -> PageResponse[RolePublic]:
    """
    角色列表 (分页 + 关键字过滤)
    :param params: 分页参数
    :param keyword: 关键字
    :param db: 数据库 session
    :return: 分页角色列表
    :rtype: PageResponse[RolePublic]
    """
    items, total = await role_service.list_roles(db, params.page, params.page_size, keyword)
    return PageResponse(
        data=[RolePublic.model_validate(item) for item in items],
        meta=PageMeta(page=params.page, page_size=params.page_size, total=total),
    )


@router.post("/roles", response_model=ApiResponse[RolePublic])
async def create_role(
    req: RoleCreate,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RolePublic]:
    """
    新增角色 (编码/名称冲突返回业务错误)
    :param req: 创建请求
    :param db: 数据库 session
    :return: 新建角色
    :rtype: ApiResponse[RolePublic]
    """
    role = await role_service.create_role(db, req)
    return success(RolePublic.model_validate(role))


@router.patch("/roles/{role_id}", response_model=ApiResponse[RolePublic])
async def update_role(
    role_id: int,
    req: RoleUpdate,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RolePublic]:
    """
    编辑角色信息 (编码不可改)
    :param role_id: 角色 id
    :param req: 更新请求
    :param db: 数据库 session
    :return: 更新后的角色
    :rtype: ApiResponse[RolePublic]
    """
    role = await role_service.update_role(db, role_id, req)
    return success(RolePublic.model_validate(role))


@router.delete("/roles/{role_id}", response_model=ApiResponse[RolePublic])
async def delete_role(
    role_id: int,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RolePublic]:
    """
    删除角色 (关联用户时拒绝删除; 返回被删角色快照)
    :param role_id: 角色 id
    :param db: 数据库 session
    :return: 被删角色信息
    :rtype: ApiResponse[RolePublic]
    """
    role = await role_service.delete_role(db, role_id)
    return success(RolePublic.model_validate(role))
