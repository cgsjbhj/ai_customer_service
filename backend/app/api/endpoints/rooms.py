#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: rooms.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据端点（列表/绑定负责人/从聊天记录同步，全部 POST 受认证保护）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.common import ApiResponse, success
from app.schemas.room import (
    RoomBindOwnerRequest,
    RoomListRequest,
    RoomListResponse,
    RoomPublic,
)
from app.services import room_service

router = APIRouter(tags=["rooms"])


@router.post("/rooms/list")
async def list_rooms(req: RoomListRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[RoomListResponse]:
    """群分页列表（可按关键字、是否已绑负责人过滤）。"""
    items, total = await room_service.list_rooms(db, req.page, req.page_size, req.keyword, req.has_owner)
    return success(
        data=RoomListResponse(
            items=[RoomPublic.model_validate(item) for item in items],
            page=req.page,
            page_size=req.page_size,
            total=total,
        )
    )


@router.post("/rooms/bind")
async def bind_owner(req: RoomBindOwnerRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[RoomPublic]:
    """绑定/更新/清除群负责人（owner_staff_id=None 清除）。"""
    room = await room_service.bind_owner(db, req)
    return success(RoomPublic.model_validate(room))


@router.post("/rooms/sync")
async def sync_rooms(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """从聊天记录同步群列表到 rooms（已存在则跳过），返回新增条数。"""
    inserted = await room_service.sync_from_chat_records(db)
    return success(data={"inserted": inserted})
