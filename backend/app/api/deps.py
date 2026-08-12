#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: deps.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: FastAPI 依赖注入 (数据库 session、当前用户等)

from typing import Optional

import jwt
from fastapi import Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.database import get_db
from app.core.exceptions import AppException
from app.core.redis import RedisClient, get_redis_client
from app.models.user import User
from app.repositories.user import UserRepository
from app.services.token_service import TokenService
from app.utils.security import decode_access_token

__all__ = [
    "get_db",
    "get_current_user",
    "get_current_user_optional",
    "require_admin",
    "get_redis_client_dep",
]


async def get_redis_client_dep() -> RedisClient:
    """
    FastAPI 依赖: 注入 RedisClient 单例 (供 get_current_user 会话校验与 auth 端点使用)
    :return: RedisClient 实例
    :rtype: RedisClient
    """
    return await get_redis_client()


async def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: RedisClient = Depends(get_redis_client_dep),
) -> User:
    """
    当前用户依赖: 解析 Authorization Bearer token, 校验 type/device/会话并加载用户

    校验顺序 (D5 + 会话校验):
      1. token 缺失/无效/过期 -> 401
      2. type != "access" 或无 device_id -> 401 (拒用 refresh_token 调业务端点)
      3. sub 非数字 -> 401
      4. 用户不存在/已删除 -> 401
      5. 账号禁用 -> 403
      6. Redis 会话不存在 (已吊销) -> 401

    副作用: 认证通过后把 token 内 device_id 写入 request.state.device_id,
            供 logout 等端点复用, 避免二次解析 token (m2)。

    :param request: 当前请求对象 (用于携带解析出的 device_id)
    :type request: Request
    :param authorization: Authorization 请求头 (格式 "Bearer <token>")
    :type authorization: Optional[str]
    :param db: 数据库 session
    :type db: AsyncSession
    :param redis_client: Redis 客户端 (会话校验)
    :type redis_client: RedisClient
    :return: 当前用户 (ORM)
    :rtype: User
    :raises AppException: token 缺失/无效/过期/类型不符/会话已吊销或账号已禁用
    """
    token = _extract_bearer_token(authorization)
    if token is None:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="未提供有效的认证信息",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证已过期, 请重新登录",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None
    except jwt.PyJWTError:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None

    if payload.get("type") != "access":
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    device_id = payload.get("device_id")
    if not device_id:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="认证信息无效",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from None

    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="用户不存在或已删除",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if not user.is_active:
        raise AppException(
            code=ErrorCode.FORBIDDEN,
            message="账号已禁用",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    # 会话校验: 该 device_id 对应 Redis 会话 key 已被删除 (吊销) 则拒绝 (spec: 会话被吊销后 access 拒绝)
    token_service = TokenService(redis_client)
    if not await token_service.session_exists(user_id, device_id):
        raise AppException(
            code=ErrorCode.UNAUTHORIZED,
            message="登录已失效, 请重新登录",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    # 暴露 device_id 供 logout 等依赖 get_current_user 的端点复用 (消除二次解析)
    request.state.device_id = device_id
    return user


async def get_current_user_optional(
    authorization: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """
    Webhook 兼容: 无 token 时返回 None 而非 401

    与 get_current_user 一致地校验 type=access (拒 refresh_token 走业务端点);
    webhook 匿名路径 (无 Authorization) 仍返回 None, 不受影响 (m4)。

    :param authorization: Authorization 请求头
    :type authorization: Optional[str]
    :param db: 数据库 session
    :type db: AsyncSession
    :return: 当前用户，无 token 时返回 None
    :rtype: Optional[User]
    """
    token = _extract_bearer_token(authorization)
    if token is None:
        return None
    try:
        payload = decode_access_token(token)
    except (jwt.ExpiredSignatureError, jwt.PyJWTError):
        return None
    if payload.get("type") != "access":
        return None
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
    user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        return None
    return user


async def require_admin(
    current: User = Depends(get_current_user),
) -> User:
    """
    管理员依赖: 复用 get_current_user, 仅当当前用户角色为管理员 (role.is_admin=True) 时放行
    :param current: 当前用户 (复用 get_current_user 依赖)
    :type current: User
    :return: 当前用户 (ORM)
    :rtype: User
    :raises AppException: 非管理员 (FORBIDDEN 403)
    """
    if current.role is None or not current.role.is_admin:
        raise AppException(
            code=ErrorCode.FORBIDDEN,
            message="需要管理员权限",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    """
    从 Authorization 头提取 Bearer token
    :param authorization: Authorization 头值
    :type authorization: Optional[str]
    :return: token 字符串, 无法解析则 None
    :rtype: Optional[str]
    """
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None
