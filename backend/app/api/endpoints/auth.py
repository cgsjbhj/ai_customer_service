#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: auth.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 认证端点 (注册/登录/当前用户/刷新/登出/改密)

import jwt
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_redis_client_dep
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import RedisClient
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
)
from app.schemas.common import ApiResponse, success
from app.schemas.user import UserPublic
from app.services import auth_service, password_service
from app.services.token_service import TokenService
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from utils.logger_setup import logger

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
    登录 (签发双 token + 建立 Redis 会话)
    :param req: 登录请求
    :param db: 数据库 session
    :return: access_token + refresh_token + device_id + 当前用户
    :rtype: ApiResponse[LoginResponse]
    """
    user, access, refresh, device_id = await auth_service.login(req, db)
    return success(
        LoginResponse(
            access_token=access,
            refresh_token=refresh,
            device_id=device_id,
            user=UserPublic.model_validate(user),
        )
    )


@router.post("/refresh", response_model=ApiResponse[RefreshResponse])
async def refresh(
    req: RefreshRequest,
    redis_client: RedisClient = Depends(get_redis_client_dep),
) -> ApiResponse[RefreshResponse]:
    """
    刷新令牌: 校验 type=refresh, 会话 active/grace jti 命中后签发新 access

    - active 命中: 轮换签发新 access + 新 refresh (旧 jti 进 60s 宽限)
    - grace 命中: 只返回新 access + 当前 active refresh, 不增发 jti (多标签页并发)
    - 其他 (含绝对超时/重放) -> 401

    :param req: 刷新请求 (refresh_token)
    :type req: RefreshRequest
    :param redis_client: Redis 客户端 (会话校验与轮换)
    :type redis_client: RedisClient
    :return: 新 access_token (+ 轮换时的新 refresh_token)
    :rtype: ApiResponse[RefreshResponse]
    :raises AppException: token 无效/过期/类型不符/会话失效 (401)
    """
    try:
        payload = decode_refresh_token(req.refresh_token)
    except jwt.ExpiredSignatureError:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="登录已过期, 请重新登录",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None
    except jwt.PyJWTError:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None

    # D5: 拒 type != refresh (防 access 冒用 refresh)
    if payload.get("type") != "refresh":
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    subject = payload.get("sub")
    device_id = payload.get("device_id")
    jti = payload.get("jti")
    session_created_at = payload.get("session_created_at")
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None
    if not device_id or not jti or session_created_at is None:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    token_service = TokenService(redis_client)
    result = await token_service.verify_and_rotate(user_id, device_id, jti)
    if result.action == "invalid":
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="登录已失效, 请重新登录",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    # 轮换/宽限均保留同一 device_id (spec: 设备标识稳定性)
    new_access = create_access_token(subject=subject, device_id=device_id)
    if result.action == "rotate":
        new_refresh = create_refresh_token(
            subject=subject,
            device_id=device_id,
            session_created_at=session_created_at,
            jti=result.new_jti,
        )
    else:  # reuse: 宽限命中复用 active_jti 重签, 不增发新 jti
        new_refresh = create_refresh_token(
            subject=subject,
            device_id=device_id,
            session_created_at=session_created_at,
            jti=result.active_jti,
        )
    return success(RefreshResponse(access_token=new_access, refresh_token=new_refresh))


@router.post("/logout", response_model=ApiResponse[dict])
async def logout(
    request: Request,
    current: User = Depends(get_current_user),
    redis_client: RedisClient = Depends(get_redis_client_dep),
) -> ApiResponse[dict]:
    """
    登出: 吊销当前 device_id 的 Redis 会话 (refresh 立即失效; access 靠会话校验即时拒绝)

    device_id 直接复用 get_current_user 已解析写入 request.state 的值, 不二次解析 token (m2)。

    :param request: 当前请求对象 (携带 get_current_user 写入的 device_id)
    :type request: Request
    :param current: 当前用户 (由 get_current_user 注入)
    :type current: User
    :param redis_client: Redis 客户端
    :type redis_client: RedisClient
    :return: 被吊销的 device_id
    :rtype: ApiResponse[dict]
    :raises AppException: request.state 无 device_id (认证异常, 401)
    """
    device_id = getattr(request.state, "device_id", None)
    if device_id is None:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    token_service = TokenService(redis_client)
    await token_service.revoke_device(current.id, device_id)
    return success({"device_id": device_id})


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
    redis_client: RedisClient = Depends(get_redis_client_dep),
) -> ApiResponse[UserPublic]:
    """
    当前用户修改自己的密码 (需 old_password); 成功后吊销该用户全部设备会话
    :param req: 改密请求
    :param current: 当前用户 (由 get_current_user 注入)
    :param db: 数据库 session
    :param redis_client: Redis 客户端 (改密后按用户吊销)
    :return: 当前用户信息 (不含密码)
    :rtype: ApiResponse[UserPublic]
    """
    await password_service.change_own_password(db, current, req)
    # 改密成功后吊销全部设备会话 (spec: 用户改密吊销全部设备, refresh 立即失效)
    # 吊销失败不阻断改密成功: 密码已 commit, 返回成功; 吊销失败留作部分失败窗口 (m3)
    token_service = TokenService(redis_client)
    try:
        await token_service.revoke_user(current.id)
    except Exception:
        logger.exception("改密后按用户吊销会话失败: user_id={}", current.id)
    return success(UserPublic.model_validate(current))
