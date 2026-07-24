#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_user_service.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户业务编排层（列表/编辑/删除）

from typing import List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.wecom_user import WecomExternalUser
from app.repositories.wecom_user import WecomExternalUserRepository
from app.schemas.wecom_user import WecomUserUpdateRequest


async def list_wecom_users(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
    user_type: Optional[int] = None,
    name: Optional[str] = None,
    group_name: Optional[str] = None,
    group_id: Optional[int] = None,
) -> Tuple[List[WecomExternalUser], int]:
    """
    分页查询外部用户列表

    :param db: 数据库 session
    :type db: AsyncSession
    :param page: 页码，从 1 开始
    :type page: int
    :param page_size: 每页条数
    :type page_size: int
    :param user_type: 用户类型精确过滤（可选）
    :type user_type: Optional[int]
    :param name: 用户名称模糊搜索（可选）
    :type name: Optional[str]
    :param group_name: 群名称模糊搜索（可选）
    :type group_name: Optional[str]
    :param group_id: 租户 ID 精确过滤（可选）
    :type group_id: Optional[int]
    :return: (用户列表, 总数)
    :rtype: Tuple[List[WecomExternalUser], int]
    """
    repo = WecomExternalUserRepository(db)
    return await repo.list_paginated(
        page=page,
        page_size=page_size,
        user_type=user_type,
        name=name,
        group_name=group_name,
        group_id=group_id,
    )


async def update_wecom_user(
    db: AsyncSession,
    req: WecomUserUpdateRequest,
) -> WecomExternalUser:
    """
    编辑单条外部用户（仅允许修改 user_type/name/group_id）

    :param db: 数据库 session
    :type db: AsyncSession
    :param req: 更新请求
    :type req: WecomUserUpdateRequest
    :return: 更新后的用户记录
    :rtype: WecomExternalUser
    :raises AppException: 用户不存在
    """
    repo = WecomExternalUserRepository(db)
    record = await repo.get_by_id(req.id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="外部用户不存在",
            status_code=404,
        )

    updated = False
    if req.user_type is not None:
        record.user_type = req.user_type
        updated = True
    if req.name is not None:
        record.name = req.name
        updated = True
    if req.group_id is not None:
        record.group_id = req.group_id
        updated = True

    if updated:
        await repo.update(record)
        await db.commit()

    return record


async def delete_wecom_user(
    db: AsyncSession,
    user_id: int,
) -> None:
    """
    逻辑删除单条外部用户

    :param db: 数据库 session
    :type db: AsyncSession
    :param user_id: 用户主键 id
    :type user_id: int
    :return: None
    :rtype: None
    :raises AppException: 用户不存在
    """
    repo = WecomExternalUserRepository(db)
    record = await repo.get_by_id(user_id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="外部用户不存在",
            status_code=404,
        )

    await repo.delete(record)
    await db.commit()
