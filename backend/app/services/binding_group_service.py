#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_group_service.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组管理业务层 — 创建/更新（聚合根全量替换）、列表、详情、删除

from typing import Any, Dict, List, Optional, Tuple

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.binding_group import BindingGroup
from app.models.staff import Staff
from app.repositories.binding_group import BindingGroupRepository
from app.schemas.binding_group import BindingGroupSaveRequest


def _invalid(msg: str) -> AppException:
    return AppException(
        code=ErrorCode.INVALID_REQUEST,
        message=msg,
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def _not_found() -> AppException:
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="绑定组不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def _validate_staff_ids(db: AsyncSession, staff_ids: List[int]) -> None:
    """
    校验员工 ID 全部存在且在职未删，否则抛 INVALID_REQUEST。

    :param db: 数据库会话
    :type db: AsyncSession
    :param staff_ids: 员工 ID 列表
    :type staff_ids: List[int]
    :return: None
    :rtype: None
    """
    if not staff_ids:
        return
    unique_ids = list(set(staff_ids))
    count = (
        await db.execute(
            select(func.count())
            .select_from(Staff)
            .where(
                Staff.id.in_(unique_ids),
                Staff.is_deleted == 0,
                Staff.is_active.is_(True),
            )
        )
    ).scalar() or 0
    if count != len(unique_ids):
        raise _invalid("存在无效或已停用的员工 ID")


async def save_group(db: AsyncSession, req: BindingGroupSaveRequest) -> BindingGroup:
    """
    创建/更新绑定组（聚合根全量替换成员与群）。

    :param db: 数据库会话
    :type db: AsyncSession
    :param req: 保存请求
    :type req: BindingGroupSaveRequest
    :return: 绑定组
    :rtype: BindingGroup
    """
    if req.time_slot not in ("day", "evening", "night", "all"):
        raise _invalid("time_slot 必须为 day/evening/night/all")
    if req.mode not in ("auto", "exclusive", "shared"):
        raise _invalid("mode 必须为 auto/exclusive/shared")
    # 去重（保序）：重复 ID 会在成员/群重置时插入重复行，触发唯一约束 → 500
    staff_ids = list(dict.fromkeys(req.staff_ids))
    roomids = list(dict.fromkeys(req.roomids))
    await _validate_staff_ids(db, staff_ids)
    repo = BindingGroupRepository(db)
    group = await repo.save_aggregate(req.id, req.name, req.time_slot, req.mode, req.is_active, staff_ids, roomids)
    if group is None:
        raise _not_found()
    await db.commit()
    await db.refresh(group)
    return group


async def list_groups(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str],
    time_slot: Optional[str],
) -> Tuple[List[Dict[str, Any]], int]:
    """
    分页列表（带成员数/群数）。

    :return: (列表项字典, 总数)
    :rtype: Tuple[List[Dict[str, Any]], int]
    """
    repo = BindingGroupRepository(db)
    groups, total = await repo.list_paginated(page, page_size, keyword, time_slot)
    counts = await repo.counts_for([g.id for g in groups])
    items = [
        {
            "id": g.id,
            "name": g.name,
            "time_slot": g.time_slot,
            "mode": g.mode,
            "is_active": g.is_active,
            "member_count": counts[g.id]["member_count"],
            "room_count": counts[g.id]["room_count"],
            "created_at": g.created_at,
            "updated_at": g.updated_at,
        }
        for g in groups
    ]
    return items, total


async def get_group_detail(db: AsyncSession, group_id: int) -> Dict[str, Any]:
    """
    绑定组详情（含成员与群）。

    :return: 详情字典
    :rtype: Dict[str, Any]
    """
    repo = BindingGroupRepository(db)
    group = await repo.get_by_id(group_id)
    if group is None:
        raise _not_found()
    members = await repo.list_members(group_id)
    rooms = await repo.list_rooms(group_id)
    return {
        "id": group.id,
        "name": group.name,
        "time_slot": group.time_slot,
        "mode": group.mode,
        "is_active": group.is_active,
        "member_count": len(members),
        "room_count": len(rooms),
        "created_at": group.created_at,
        "updated_at": group.updated_at,
        "members": members,
        "rooms": rooms,
    }


async def delete_group(db: AsyncSession, group_id: int) -> None:
    """
    逻辑删除绑定组（成员/群保留行，配对口径按 is_deleted 过滤自动失效）。

    :return: None
    :rtype: None
    """
    repo = BindingGroupRepository(db)
    group = await repo.get_by_id(group_id)
    if group is None:
        raise _not_found()
    await repo.delete(group)
    await db.commit()
