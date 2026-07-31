#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registration_codes.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 注册码管理端点 (列表/新增/删除), 全部受 get_current_user 保护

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
from app.schemas.registration_code import RegistrationCodeCreate, RegistrationCodePublic
from app.services import registration_code_service

router = APIRouter(tags=["registration-codes"])


@router.get("/registration-codes", response_model=PageResponse[RegistrationCodePublic])
async def list_registration_codes(
    params: PaginationParams = Depends(),
    status: Optional[int] = Query(default=None, description="状态过滤 (0=未使用, 1=已使用)"),
    db: AsyncSession = Depends(get_db),
) -> PageResponse[RegistrationCodePublic]:
    """
    注册码列表 (分页 + 状态过滤, 展示 code/状态/使用情况)
    :param params: 分页参数
    :param status: 状态过滤
    :param db: 数据库 session
    :return: 分页注册码列表
    :rtype: PageResponse[RegistrationCodePublic]
    """
    items, total = await registration_code_service.list_codes(db, params.page, params.page_size, status)
    return PageResponse(
        data=[RegistrationCodePublic.model_validate(item) for item in items],
        meta=PageMeta(page=params.page, page_size=params.page_size, total=total),
    )


@router.post("/registration-codes", response_model=ApiResponse[RegistrationCodePublic])
async def create_registration_code(
    req: RegistrationCodeCreate,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RegistrationCodePublic]:
    """
    新增注册码 (code 留空自动生成唯一码; 重复返回业务错误)
    :param req: 创建请求
    :param db: 数据库 session
    :return: 新建注册码
    :rtype: ApiResponse[RegistrationCodePublic]
    """
    instance = await registration_code_service.create_code(db, req)
    return success(RegistrationCodePublic.model_validate(instance))


@router.delete("/registration-codes/{code_id}", response_model=ApiResponse[RegistrationCodePublic])
async def delete_registration_code(
    code_id: int,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RegistrationCodePublic]:
    """
    删除注册码 (未使用与已使用均可删; 返回被删快照)
    :param code_id: 注册码 id
    :param db: 数据库 session
    :return: 被删注册码信息
    :rtype: ApiResponse[RegistrationCodePublic]
    """
    instance = await registration_code_service.delete_code(db, code_id)
    return success(RegistrationCodePublic.model_validate(instance))
