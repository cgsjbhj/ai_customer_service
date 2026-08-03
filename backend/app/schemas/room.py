#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据 Pydantic 契约

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class RoomListRequest(CSTBaseModel):
    """群分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="关键字（群名/群 ID）")
    has_owner: Optional[bool] = Field(default=None, description="按是否已绑负责人过滤")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class RoomBindOwnerRequest(CSTBaseModel):
    """绑定/更新群负责人请求。"""

    roomid: str = Field(..., description="企微群 ID")
    owner_staff_id: Optional[int] = Field(default=None, description="负责人员工 ID（None=清除绑定）")


class RoomPublic(CSTBaseModel):
    """群响应。"""

    id: int
    roomid: str
    room_name: Optional[str] = None
    owner_staff_id: Optional[int] = None
    owner_wx_user_id: Optional[str] = None
    owner_name: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RoomListResponse(CSTBaseModel):
    """群分页数据。"""

    items: list[RoomPublic]
    page: int
    page_size: int
    total: int
