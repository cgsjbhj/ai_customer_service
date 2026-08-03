#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: users.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 用户管理端点 (列表/编辑/禁用/删除), 全部受 get_current_user 保护

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_admin
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest
from app.schemas.common import (
    ApiResponse,
    PageMeta,
    PageResponse,
    PaginationParams,
    success,
)
from app.schemas.user import UserPublic, UserUpdate
from app.services import password_service, user_service

router = APIRouter(tags=["users"])


@router.get("/users", response_model=PageResponse[UserPublic])
async def list_users(
    params: PaginationParams = Depends(),
    keyword: Optional[str] = Query(default=None, description="关键字 (用户名/邮箱)"),
    db: AsyncSession = Depends(get_db),
) -> PageResponse[UserPublic]:
    """
    用户列表 (分页 + 关键字过滤)
    :param params: 分页参数
    :param keyword: 关键字
    :param db: 数据库 session
    :return: 分页用户列表
    :rtype: PageResponse[UserPublic]
    """
    items, total = await user_service.list_users(db, params.page, params.page_size, keyword)
    return PageResponse(
        data=[UserPublic.model_validate(item) for item in items],
        meta=PageMeta(page=params.page, page_size=params.page_size, total=total),
    )


@router.patch("/users/{user_id}", response_model=ApiResponse[UserPublic])
async def update_user(
    user_id: int,
    req: UserUpdate,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    编辑用户基本信息与角色关联 (不接受密码哈希明文)
    :param user_id: 用户 id
    :param req: 更新请求
    :param db: 数据库 session
    :return: 更新后的用户
    :rtype: ApiResponse[UserPublic]
    """
    user = await user_service.update_user(db, user_id, req)
    return success(UserPublic.model_validate(user))


@router.patch("/users/{user_id}/active", response_model=ApiResponse[UserPublic])
async def set_user_active(
    user_id: int,
    is_active: bool = Query(..., description="目标启用状态"),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    切换用户启用状态 (禁用后该用户无法登录)
    :param user_id: 用户 id
    :param is_active: 目标状态
    :param db: 数据库 session
    :return: 更新后的用户
    :rtype: ApiResponse[UserPublic]
    """
    user = await user_service.set_active(db, user_id, is_active)
    return success(UserPublic.model_validate(user))


@router.delete("/users/{user_id}", response_model=ApiResponse[UserPublic])
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    删除用户 (返回被删用户快照; 删除后其 token 因用户不存在而失效)
    :param user_id: 用户 id
    :param db: 数据库 session
    :return: 被删用户信息
    :rtype: ApiResponse[UserPublic]
    """
    user = await user_service.delete_user(db, user_id)
    return success(UserPublic.model_validate(user))


@router.post("/users/{user_id}/reset-password", response_model=ApiResponse[UserPublic])
async def reset_user_password(
    user_id: int,
    req: ChangePasswordRequest,
    current: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    管理员重置指定用户密码 (无需旧密码; 仅管理员)
    :param user_id: 目标用户 id
    :param req: 改密请求 (可不传 old_password)
    :param current: 当前管理员 (由 require_admin 注入)
    :param db: 数据库 session
    :return: 被重置密码的用户
    :rtype: ApiResponse[UserPublic]
    """
    user = await password_service.reset_user_password(db, user_id, req)
    return success(UserPublic.model_validate(user))
