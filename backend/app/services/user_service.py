#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: user_service.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 用户管理业务逻辑 (列表/编辑/禁用/删除)

from typing import List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserUpdate


def _user_not_found() -> AppException:
    """
    构造用户不存在的业务异常
    :return: NOT_FOUND 业务异常
    :rtype: AppException
    """
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="用户不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def list_users(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
) -> Tuple[List[User], int]:
    """
    分页查询用户, 支持关键字过滤
    :param db: 数据库 session
    :param page: 页码
    :param page_size: 每页条数
    :param keyword: 关键字 (可选)
    :return: (用户列表, 总数)
    :rtype: Tuple[List[User], int]
    """
    return await UserRepository(db).list_paginated(page, page_size, keyword)


async def update_user(db: AsyncSession, user_id: int, req: UserUpdate) -> User:
    """
    编辑用户基本信息与角色关联 (仅更新提供的字段, 不接受密码哈希明文)
    :param db: 数据库 session
    :param user_id: 用户 id
    :param req: 更新请求
    :return: 更新后的用户 (ORM)
    :rtype: User
    :raises AppException: 用户不存在
    """
    repo = UserRepository(db)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise _user_not_found()

    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(user, key, value)
    user = await repo.update(user)
    await db.commit()
    return user


async def set_active(db: AsyncSession, user_id: int, is_active: bool) -> User:
    """
    切换用户启用状态 (被禁用用户在登录流程中被拒绝)
    :param db: 数据库 session
    :param user_id: 用户 id
    :param is_active: 目标状态
    :return: 更新后的用户 (ORM)
    :rtype: User
    :raises AppException: 用户不存在
    """
    repo = UserRepository(db)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise _user_not_found()

    user = await repo.set_active(user, is_active)
    await db.commit()
    return user


async def delete_user(db: AsyncSession, user_id: int) -> User:
    """
    删除用户, 返回被删用户快照 (删除后其 token 因用户不存在而失效)
    :param db: 数据库 session
    :param user_id: 用户 id
    :return: 被删用户快照 (ORM)
    :rtype: User
    :raises AppException: 用户不存在
    """
    repo = UserRepository(db)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise _user_not_found()

    await repo.delete(user)
    await db.commit()
    return user
