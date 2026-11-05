#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: implementation_groups.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组管理端点（全部 POST，受 get_current_user 保护）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.common import ApiResponse, success
from app.schemas.implementation_group import (
    ImplementationGroupCreate,
    ImplementationGroupDeleteRequest,
    ImplementationGroupListRequest,
    ImplementationGroupListResponse,
    ImplementationGroupMemberPublic,
    ImplementationGroupPublic,
    ImplementationGroupUpdate,
)
from app.services import implementation_group_service

router = APIRouter(tags=["implementation-groups"])


def _to_public(group, members) -> ImplementationGroupPublic:
    """
    (实施组, 成员 ORM 列表) → 响应契约。

    :param group: 实施组 ORM
    :param members: 成员 Staff ORM 列表
    :return: 响应对象
    :rtype: ImplementationGroupPublic
    """
    return ImplementationGroupPublic(
        id=group.id,
        name=group.name,
        is_active=group.is_active,
        created_at=group.created_at,
        members=[
            ImplementationGroupMemberPublic(
                staff_id=s.id, staff_name=getattr(s, "name", None), wx_user_id=getattr(s, "wx_user_id", None)
            )
            for s in members
        ],
    )


@router.post("/implementation-groups/list")
async def list_groups(
    req: ImplementationGroupListRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ImplementationGroupListResponse]:
    """
    实施组分页列表（含成员明细）。
    :param req: 列表请求
    :param db: 数据库 session
    :return: 实施组分页数据
    :rtype: ApiResponse[ImplementationGroupListResponse]
    """
    items, total = await implementation_group_service.list_groups(
        db, req.page, req.page_size, req.keyword, req.is_active
    )
    return success(
        data=ImplementationGroupListResponse(
            items=[_to_public(g, members) for g, members in items],
            page=req.page,
            page_size=req.page_size,
            total=total,
        )
    )


@router.post("/implementation-groups/create")
async def create_group(
    req: ImplementationGroupCreate, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ImplementationGroupPublic]:
    """
    新增实施组（成员可跨部门多选，非法成员整体拒绝）。
    :param req: 创建请求
    :param db: 数据库 session
    :return: 新建实施组
    :rtype: ApiResponse[ImplementationGroupPublic]
    """
    group, members = await implementation_group_service.create_group(db, req)
    return success(_to_public(group, members))


@router.post("/implementation-groups/update")
async def update_group(
    req: ImplementationGroupUpdate, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ImplementationGroupPublic]:
    """
    编辑实施组（staff_ids 提交即全量替换成员）。
    :param req: 更新请求
    :param db: 数据库 session
    :return: 更新后实施组
    :rtype: ApiResponse[ImplementationGroupPublic]
    """
    group, members = await implementation_group_service.update_group(db, req)
    return success(_to_public(group, members))


@router.post("/implementation-groups/delete")
async def delete_group(
    req: ImplementationGroupDeleteRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ImplementationGroupPublic]:
    """
    逻辑删除实施组。
    :param req: 删除请求
    :param db: 数据库 session
    :return: 被删实施组快照
    :rtype: ApiResponse[ImplementationGroupPublic]
    """
    group = await implementation_group_service.delete_group(db, req.id)
    return success(_to_public(group, []))
