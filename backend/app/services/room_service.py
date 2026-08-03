#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_service.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据业务逻辑（列表/绑定负责人/从聊天记录同步）

from typing import Dict, List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.room import Room
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.schemas.room import RoomBindOwnerRequest


def _room_not_found() -> AppException:
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="群不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def list_rooms(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
    has_owner: Optional[bool] = None,
) -> Tuple[List[Room], int]:
    """分页查询群。"""
    return await RoomRepository(db).list_paginated(page, page_size, keyword, has_owner)


async def bind_owner(db: AsyncSession, req: RoomBindOwnerRequest) -> Room:
    """
    绑定/更新/清除群负责人。
    :param req: roomid + owner_staff_id（None 清除）
    :raises AppException: 群不存在 / 员工不存在
    """
    repo = RoomRepository(db)
    owner_wx_user_id: Optional[str] = None
    owner_name: Optional[str] = None
    if req.owner_staff_id is not None:
        staff = await StaffRepository(db).get_by_id(req.owner_staff_id)
        if staff is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="员工不存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        owner_wx_user_id = staff.wx_user_id
        owner_name = staff.name
    room = await repo.set_owner(req.roomid, req.owner_staff_id, owner_wx_user_id, owner_name)
    if room is None:
        raise _room_not_found()
    await db.commit()
    return room


async def sync_from_chat_records(db: AsyncSession) -> int:
    """从 chat_record_days 同步群列表到 rooms，返回新增条数。"""
    inserted = await RoomRepository(db).sync_from_chat_records()
    await db.commit()
    return inserted


async def map_roomid_to_owner_userid(db: AsyncSession, roomids: List[str]) -> Dict[str, str]:
    """批量查询 roomid → 负责人 wx_user_id（供报告配对过滤用）。"""
    return await RoomRepository(db).map_roomid_to_owner_userid(roomids)
