#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: implementation_group_service.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组管理业务逻辑（列表/新增/编辑/删除；成员全量替换 + 在职校验）

from typing import List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.implementation_group import ImplementationGroup
from app.models.staff import Staff
from app.repositories.implementation_group import ImplementationGroupRepository
from app.schemas.implementation_group import ImplementationGroupCreate, ImplementationGroupUpdate


def _group_not_found() -> AppException:
    """构造实施组不存在的业务异常。"""
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="实施组不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def _validate_members(repo: ImplementationGroupRepository, staff_ids: List[int]) -> None:
    """
    校验成员员工全部存在且未删除，非法整体拒绝。

    :param repo: 实施组仓库
    :param staff_ids: 员工 ID 列表
    :return: None
    :rtype: None
    :raises AppException: 含不存在/已删除员工
    """
    invalid = await repo.validate_staff_ids(staff_ids)
    if invalid:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message=f"成员员工不存在或已删除: {', '.join(str(i) for i in invalid)}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


async def list_groups(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
    is_active: Optional[bool] = None,
) -> Tuple[List[Tuple[ImplementationGroup, List[Staff]]], int]:
    """
    分页查询实施组（含成员明细）。

    :param db: 数据库 session
    :param page: 页码
    :param page_size: 每页条数
    :param keyword: 关键字（组名）
    :param is_active: 启停过滤
    :return: ([(实施组, 成员列表)], 总数)
    :rtype: Tuple[List[Tuple[ImplementationGroup, List[Staff]]], int]
    """
    return await ImplementationGroupRepository(db).list_paginated(page, page_size, keyword, is_active)


async def create_group(db: AsyncSession, req: ImplementationGroupCreate) -> Tuple[ImplementationGroup, List[Staff]]:
    """
    新增实施组并写入成员；名称冲突（含逻辑删除）或成员非法时整体拒绝。

    :param db: 数据库 session
    :param req: 创建请求
    :return: (新建实施组, 成员列表)
    :rtype: Tuple[ImplementationGroup, List[Staff]]
    :raises AppException: 名称已存在/成员非法
    """
    repo = ImplementationGroupRepository(db)
    if await repo.get_by_name(req.name) is not None:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="实施组名称已存在",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    await _validate_members(repo, req.staff_ids)
    group = await repo.add(
        ImplementationGroup(name=req.name, is_active=req.is_active if req.is_active is not None else True)
    )
    await repo.replace_members(group.id, req.staff_ids)
    await db.commit()
    result = await repo.get_with_members(group.id)
    return result if result is not None else (group, [])


async def update_group(db: AsyncSession, req: ImplementationGroupUpdate) -> Tuple[ImplementationGroup, List[Staff]]:
    """
    编辑实施组（改名排自身冲突）；staff_ids 提交即全量替换成员。

    :param db: 数据库 session
    :param req: 更新请求
    :return: (更新后实施组, 成员列表)
    :rtype: Tuple[ImplementationGroup, List[Staff]]
    :raises AppException: 实施组不存在/名称已存在/成员非法
    """
    repo = ImplementationGroupRepository(db)
    group = await repo.get_by_id(req.id)
    if group is None:
        raise _group_not_found()
    if req.name is not None:
        existing = await repo.get_by_name(req.name)
        if existing is not None and existing.id != req.id:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="实施组名称已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        group.name = req.name
    if req.is_active is not None:
        group.is_active = req.is_active
    await repo.update(group)
    if req.staff_ids is not None:
        await _validate_members(repo, req.staff_ids)
        await repo.replace_members(group.id, req.staff_ids)
    await db.commit()
    result = await repo.get_with_members(group.id)
    return result if result is not None else (group, [])


async def delete_group(db: AsyncSession, group_id: int) -> ImplementationGroup:
    """
    逻辑删除实施组（成员关联随组失效，物理行由 ON DELETE CASCADE 兜底不触发）。

    :param db: 数据库 session
    :param group_id: 实施组 ID
    :return: 被删实施组快照
    :rtype: ImplementationGroup
    :raises AppException: 实施组不存在
    """
    repo = ImplementationGroupRepository(db)
    group = await repo.get_by_id(group_id)
    if group is None:
        raise _group_not_found()
    await repo.delete(group)
    await db.commit()
    return group
