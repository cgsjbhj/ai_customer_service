#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: auth.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 认证端点 (注册/登录/当前用户)

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
)
from app.schemas.common import ApiResponse, success
from app.schemas.user import UserPublic
from app.services import auth_service, password_service

router = APIRouter(tags=["auth"])


@router.post("/register", response_model=ApiResponse[UserPublic])
async def register(
    req: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    注册 (凭注册码)
    :param req: 注册请求
    :param db: 数据库 session
    :return: 新建用户信息 (不含密码)
    :rtype: ApiResponse[UserPublic]
    """
    user = await auth_service.register(req, db)
    return success(UserPublic.model_validate(user))


@router.post("/login", response_model=ApiResponse[LoginResponse])
async def login(
    req: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[LoginResponse]:
    """
    登录 (签发 JWT)
    :param req: 登录请求
    :param db: 数据库 session
    :return: token + 当前用户
    :rtype: ApiResponse[LoginResponse]
    """
    user, token = await auth_service.login(req, db)
    return success(LoginResponse(access_token=token, user=UserPublic.model_validate(user)))


@router.get("/me", response_model=ApiResponse[UserPublic])
async def me(current: User = Depends(get_current_user)) -> ApiResponse[UserPublic]:
    """
    获取当前用户 (需认证)
    :param current: 当前登录用户 (由 get_current_user 注入)
    :return: 当前用户信息
    :rtype: ApiResponse[UserPublic]
    """
    return success(UserPublic.model_validate(current))


@router.post("/change-password", response_model=ApiResponse[UserPublic])
async def change_password(
    req: ChangePasswordRequest,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[UserPublic]:
    """
    当前用户修改自己的密码 (需 old_password)
    :param req: 改密请求
    :param current: 当前用户 (由 get_current_user 注入)
    :param db: 数据库 session
    :return: 当前用户信息 (不含密码)
    :rtype: ApiResponse[UserPublic]
    """
    await password_service.change_own_password(db, current, req)
    return success(UserPublic.model_validate(current))
