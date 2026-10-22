#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_groups.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组管理端点（创建/更新/列表/详情/删除，全部 POST 受认证保护）

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.schemas.binding_group import (
    BindingGroupDetail,
    BindingGroupIdRequest,
    BindingGroupListRequest,
    BindingGroupListResponse,
    BindingGroupPublic,
    BindingGroupSaveRequest,
)
from app.schemas.common import ApiResponse, success
from app.services import binding_group_service

router = APIRouter(tags=["binding-groups"])


def _binding_group_readonly() -> AppException:
    """绑定组写入口已由统一群绑定（rooms/bindings）取代，只读过渡期拒绝写入。"""
    return AppException(
        code=ErrorCode.INVALID_REQUEST,
        message="绑定组已由统一群绑定取代，请在「群绑定管理」中维护绑定关系",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


@router.post("/binding-groups/save")
async def save_binding_group(
    req: BindingGroupSaveRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[BindingGroupPublic]:
    """创建/更新绑定组（只读过渡期已拒绝写入，统一群绑定取代）。"""
    raise _binding_group_readonly()


@router.post("/binding-groups/list")
async def list_binding_groups(
    req: BindingGroupListRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[BindingGroupListResponse]:
    """绑定组分页列表（含成员数/群数）。"""
    items, total = await binding_group_service.list_groups(db, req.page, req.page_size, req.keyword, req.time_slot)
    return success(
        data=BindingGroupListResponse(
            items=[BindingGroupPublic.model_validate(item) for item in items],
            page=req.page,
            page_size=req.page_size,
            total=total,
        )
    )


@router.post("/binding-groups/get")
async def get_binding_group(
    req: BindingGroupIdRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[BindingGroupDetail]:
    """绑定组详情（含成员与群）。"""
    detail = await binding_group_service.get_group_detail(db, req.id)
    return success(BindingGroupDetail.model_validate(detail))


@router.post("/binding-groups/delete")
async def delete_binding_group(req: BindingGroupIdRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """逻辑删除绑定组（只读过渡期已拒绝写入，统一群绑定取代）。"""
    raise _binding_group_readonly()
