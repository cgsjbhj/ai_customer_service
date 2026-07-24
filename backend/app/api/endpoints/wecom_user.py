#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_user.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户 API 端点（全部 POST 方法）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.schemas.wecom_user import (
    DeleteRequest,
    WecomUserItem,
    WecomUserListRequest,
    WecomUserListResponse,
    WecomUserUpdateRequest,
)
from app.services import wecom_user_service

router = APIRouter(tags=["wecom-user"])


@router.post("/wecom-user/list", response_model=ApiResponse[WecomUserListResponse])
async def list_wecom_users(
    req: WecomUserListRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[WecomUserListResponse]:
    """
    外部用户列表（分页 + 多条件过滤）

    :param req: 查询请求
    :type req: WecomUserListRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :param current_user: 当前用户
    :type current_user: User
    :return: 统一响应，data 内含 items/total/page/page_size
    :rtype: ApiResponse[WecomUserListResponse]
    """
    items, total = await wecom_user_service.list_wecom_users(
        db=db,
        page=req.page,
        page_size=req.page_size,
        user_type=req.user_type,
        name=req.name,
        group_name=req.group_name,
        group_id=req.group_id,
    )
    return success(
        data=WecomUserListResponse(
            items=[WecomUserItem.model_validate(item) for item in items],
            total=total,
            page=req.page,
            page_size=req.page_size,
        )
    )


@router.post("/wecom-user/update", response_model=ApiResponse[WecomUserItem])
async def update_wecom_user(
    req: WecomUserUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[WecomUserItem]:
    """
    编辑单条外部用户（仅允许修改 user_type/name/group_id）

    :param req: 更新请求
    :type req: WecomUserUpdateRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :param current_user: 当前用户
    :type current_user: User
    :return: 更新后的用户记录
    :rtype: ApiResponse[WecomUserItem]
    """
    record = await wecom_user_service.update_wecom_user(db=db, req=req)
    return success(WecomUserItem.model_validate(record))


@router.post("/wecom-user/delete", response_model=ApiResponse[None])
async def delete_wecom_user(
    req: DeleteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """
    逻辑删除单条外部用户

    :param req: 删除请求
    :type req: DeleteRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :param current_user: 当前用户
    :type current_user: User
    :return: 空响应
    :rtype: ApiResponse[None]
    """
    await wecom_user_service.delete_wecom_user(db=db, user_id=req.id)
    return success(msg="删除成功")
