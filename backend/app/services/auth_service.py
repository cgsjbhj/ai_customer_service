#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: auth_service.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 认证业务逻辑 (注册凭注册码扣减、登录签发 JWT)

from datetime import datetime, timezone
from typing import Tuple
from uuid import uuid4

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis_client
from app.models.registration_code import RegistrationCodeStatus
from app.models.user import User
from app.repositories.registration_code import RegistrationCodeRepository
from app.repositories.user import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.token_service import TokenService
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    verify_password,
)


async def register(req: RegisterRequest, db: AsyncSession) -> User:
    """
    注册: 校验注册码有效且数量 > 0, 行级锁扣减, 用户名不重复
    :param req: 注册请求
    :type req: RegisterRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :return: 新建用户 (ORM, 不含明文密码)
    :rtype: User
    :raises AppException: 注册码无效/已耗尽/用户名已存在
    """
    user_repo = UserRepository(db)
    code_repo = RegistrationCodeRepository(db)

    # 行级锁查询注册码 (FOR UPDATE, 阻塞并发注册)
    reg_code = await code_repo.get_by_code_for_update(req.registration_code)
    if reg_code is None:
        raise AppException(
            code=ErrorCode.REGISTRATION_CODE_INVALID,
            message="注册码无效",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if reg_code.status == RegistrationCodeStatus.EXHAUSTED or reg_code.quantity <= 0:
        raise AppException(
            code=ErrorCode.REGISTRATION_CODE_USED,
            message="注册码已耗尽",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    existing = await user_repo.get_by_username(req.username)
    if existing is not None:
        raise AppException(
            code=ErrorCode.USERNAME_ALREADY_EXISTS,
            message="用户名已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = User(
        username=req.username,
        nickname=req.nickname,
        password_hash=hash_password(req.password),
        email=req.email,
    )
    user = await user_repo.add(user)

    # 扣减注册码数量 (行级锁已在 get_by_code_for_update 中持有)
    await code_repo.consume(reg_code)

    await db.commit()
    return user


async def login(req: LoginRequest, db: AsyncSession) -> Tuple[User, str, str, str]:
    """
    登录: 校验用户名/密码与账号未禁用, 成功签发双 token 并建立 Redis 会话

    流程 (D2/D3/D8):
      1. 生成本次会话唯一 device_id (uuid4)
      2. 签发 access_token (type=access, 30min) 与 refresh_token (type=refresh, 7d 绝对超时)
      3. 将 refresh 的 jti 作为 active_jti 写入 Redis 会话, 并 SADD 设备索引

    :param req: 登录请求
    :type req: LoginRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :return: (用户 ORM, access_token, refresh_token, device_id)
    :rtype: Tuple[User, str, str, str]
    :raises AppException: 用户名或密码错误/账号已禁用
    """
    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(req.username)
    if user is None or not verify_password(req.password, user.password_hash):
        raise AppException(
            code=ErrorCode.INVALID_CREDENTIALS,
            message="用户名或密码错误",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if not user.is_active:
        raise AppException(
            code=ErrorCode.ACCOUNT_DISABLED,
            message="账号已禁用",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    device_id = str(uuid4())
    now = datetime.now(timezone.utc)
    session_created_at = int(now.timestamp())
    access = create_access_token(subject=str(user.id), device_id=device_id)
    refresh = create_refresh_token(subject=str(user.id), device_id=device_id, session_created_at=session_created_at)

    # 建立 Redis 会话 + 设备索引
    redis_client = await get_redis_client()
    token_service = TokenService(redis_client)
    jti = decode_refresh_token(refresh)["jti"]
    await token_service.store_session(user.id, device_id, jti, session_created_at)

    return user, access, refresh, device_id
