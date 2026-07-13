#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: password_service.py
# @Author: 金松
# @Date: 2026/7/8
# @Desc: 密码业务逻辑 (本人改密 / 管理员重置他人密码)

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.auth import ChangePasswordRequest
from app.utils.security import hash_password, verify_password


async def change_own_password(db: AsyncSession, user: User, req: ChangePasswordRequest) -> User:
    """
    当前用户修改自己的密码: 校验旧密码 -> 校验两次一致 -> 更新并提交
    :param db: 数据库 session
    :param user: 当前用户 (ORM)
    :param req: 改密请求 (需 old_password)
    :return: 更新后的用户 (ORM)
    :rtype: User
    :raises AppException: 旧密码错误 (OLD_PASSWORD_INCORRECT 400) / 两次密码不一致 (PASSWORD_MISMATCH 400)
    """
    if not verify_password(req.old_password or "", user.password_hash):
        raise AppException(
            code=ErrorCode.OLD_PASSWORD_INCORRECT,
            message="旧密码错误",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if req.new_password != req.confirm_password:
        raise AppException(
            code=ErrorCode.PASSWORD_MISMATCH,
            message="两次输入的密码不一致",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    user.password_hash = hash_password(req.new_password)
    await db.commit()
    return user


async def reset_user_password(db: AsyncSession, user_id: int, req: ChangePasswordRequest) -> User:
    """
    管理员重置指定用户密码 (无需旧密码): 校验两次一致 -> 查用户 -> 更新并提交
    :param db: 数据库 session
    :param user_id: 目标用户 id
    :param req: 改密请求 (可不传 old_password)
    :return: 更新后的用户 (ORM)
    :rtype: User
    :raises AppException: 两次密码不一致 (PASSWORD_MISMATCH 400) / 用户不存在 (NOT_FOUND 404)
    """
    if req.new_password != req.confirm_password:
        raise AppException(
            code=ErrorCode.PASSWORD_MISMATCH,
            message="两次输入的密码不一致",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="用户不存在",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    user.password_hash = hash_password(req.new_password)
    await db.commit()
    return user
