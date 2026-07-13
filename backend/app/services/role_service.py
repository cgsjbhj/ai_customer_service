#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: role_service.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 角色管理业务逻辑 (列表/新增/编辑/删除)

from enum import IntEnum
from typing import List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.role import Role
from app.repositories.role import RoleRepository
from app.repositories.user import UserRepository
from app.schemas.role import RoleCreate, RoleUpdate


class RoleErrorCode(IntEnum):
    """
    角色域业务错误码
    说明: constants.py 因任务 scope 隔离未含角色冲突码, 暂定义于此与角色服务同处
    """

    CODE_EXISTS = 4101  # 角色编码已存在
    NAME_EXISTS = 4102  # 角色名称已存在
    IN_USE = 4103  # 角色已关联用户, 无法删除


def _role_not_found() -> AppException:
    """
    构造角色不存在的业务异常
    :return: NOT_FOUND 业务异常
    :rtype: AppException
    """
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="角色不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def list_roles(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
) -> Tuple[List[Role], int]:
    """
    分页查询角色, 支持关键字过滤
    :param db: 数据库 session
    :param page: 页码
    :param page_size: 每页条数
    :param keyword: 关键字 (可选)
    :return: (角色列表, 总数)
    :rtype: Tuple[List[Role], int]
    """
    return await RoleRepository(db).list_paginated(page, page_size, keyword)


async def create_role(db: AsyncSession, req: RoleCreate) -> Role:
    """
    新增角色, 编码或名称冲突时返回业务错误
    :param db: 数据库 session
    :param req: 创建请求
    :return: 新建角色 (ORM)
    :rtype: Role
    :raises AppException: 编码/名称已存在
    """
    repo = RoleRepository(db)
    if await repo.get_by_code(req.code) is not None:
        raise AppException(
            code=RoleErrorCode.CODE_EXISTS,
            message="角色编码已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if await repo.get_by_name(req.name) is not None:
        raise AppException(
            code=RoleErrorCode.NAME_EXISTS,
            message="角色名称已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if req.is_admin and await repo.get_admin_role() is not None:
        raise AppException(
            code=ErrorCode.ADMIN_ROLE_EXISTS,
            message="管理员角色已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    role = Role(name=req.name, code=req.code, description=req.description, is_admin=req.is_admin)
    role = await repo.add(role)
    await db.commit()
    return role


async def update_role(db: AsyncSession, role_id: int, req: RoleUpdate) -> Role:
    """
    编辑角色信息 (编码不可改; 改名时排除自身的名称冲突检查)
    :param db: 数据库 session
    :param role_id: 角色 id
    :param req: 更新请求
    :return: 更新后的角色 (ORM)
    :rtype: Role
    :raises AppException: 角色不存在/名称已存在
    """
    repo = RoleRepository(db)
    role = await repo.get_by_id(role_id)
    if role is None:
        raise _role_not_found()

    data = req.model_dump(exclude_unset=True)
    if "name" in data:
        existing = await repo.get_by_name(data["name"])
        if existing is not None and existing.id != role_id:
            raise AppException(
                code=RoleErrorCode.NAME_EXISTS,
                message="角色名称已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    if data.get("is_admin"):
        existing = await repo.get_admin_role()
        if existing is not None and existing.id != role_id:
            raise AppException(
                code=ErrorCode.ADMIN_ROLE_EXISTS,
                message="管理员角色已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    for key, value in data.items():
        setattr(role, key, value)
    role = await repo.update(role)
    await db.commit()
    return role


async def delete_role(db: AsyncSession, role_id: int) -> Role:
    """
    删除角色: 存在关联用户时拒绝删除并返回业务错误, 否则删除
    :param db: 数据库 session
    :param role_id: 角色 id
    :return: 被删角色快照 (ORM)
    :rtype: Role
    :raises AppException: 角色不存在/角色已关联用户
    """
    repo = RoleRepository(db)
    role = await repo.get_by_id(role_id)
    if role is None:
        raise _role_not_found()

    if role.is_admin:
        raise AppException(
            code=ErrorCode.ADMIN_ROLE_NOT_DELETABLE,
            message="管理员角色不可删除",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    user_count = await UserRepository(db).count_by_role_id(role_id)
    if user_count > 0:
        raise AppException(
            code=RoleErrorCode.IN_USE,
            message="角色已关联用户, 无法删除",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    await repo.delete(role)
    await db.commit()
    return role
