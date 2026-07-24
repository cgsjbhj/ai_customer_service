#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: auth_service.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 认证业务逻辑 (注册凭注册码扣减、登录签发 JWT)

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.registration_code import RegistrationCodeStatus
from app.models.user import User
from app.repositories.registration_code import RegistrationCodeRepository
from app.repositories.user import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest
from app.utils.security import create_access_token, hash_password, verify_password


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


async def login(req: LoginRequest, db: AsyncSession) -> tuple[User, str]:
    """
    登录: 校验用户名/密码与账号未禁用, 成功签发 JWT access_token
    :param req: 登录请求
    :type req: LoginRequest
    :param db: 数据库 session
    :type db: AsyncSession
    :return: (用户 ORM, access_token)
    :rtype: tuple[User, str]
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

    token = create_access_token(subject=str(user.id))
    return user, token
