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
    RoomBindingsGetRequest,
    RoomBindingsResponse,
    RoomBindingsSaveRequest,
    RoomBindOwnerRequest,
    RoomExportResponse,
    RoomImportRequest,
    RoomImportResponse,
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


@router.post("/rooms/bindings/save")
async def save_room_bindings(
    req: RoomBindingsSaveRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[RoomPublic]:
    """保存群绑定（按群全量替换绑定集合，员工/部门混合；两列表均空=清空绑定）。"""
    room = await room_service.save_room_bindings(db, req.roomid, req.staff_ids, req.department_ids)
    return success(RoomPublic.model_validate(room))


@router.post("/rooms/bindings/get")
async def get_room_bindings(
    req: RoomBindingsGetRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[RoomBindingsResponse]:
    """查询群绑定明细（含部门绑定的在职成员预览）。"""
    data = await room_service.get_room_bindings(db, req.roomid)
    return success(data=RoomBindingsResponse(**data))


@router.post("/rooms/bindings/clear")
async def clear_room_bindings(
    req: RoomBindingsGetRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[RoomPublic]:
    """清空群绑定（等价 bindings/save 传空集合）。"""
    room = await room_service.save_room_bindings(db, req.roomid, [], [])
    return success(RoomPublic.model_validate(room))


@router.post("/rooms/sync")
async def sync_rooms(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """从聊天记录同步群列表到 rooms（已存在则跳过），返回新增条数。"""
    inserted = await room_service.sync_from_chat_records(db)
    return success(data={"inserted": inserted})


@router.post("/rooms/export")
async def export_rooms_endpoint(
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[RoomExportResponse]:
    """导出全部有效群及负责人为 xlsx（base64 走统一响应）。"""
    filename, content_base64 = await room_service.export_rooms(db)
    return success(data=RoomExportResponse(filename=filename, content_base64=content_base64))


@router.post("/rooms/import")
async def import_rooms_endpoint(
    req: RoomImportRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[RoomImportResponse]:
    """导入 xlsx 批量绑定负责人（A=群ID，E=负责人企微ID，留空=清除绑定）。"""
    result = await room_service.import_room_bindings(db, req.content_base64)
    return success(data=RoomImportResponse(**result))
