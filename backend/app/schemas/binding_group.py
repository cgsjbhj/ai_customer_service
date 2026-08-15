#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_group.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组管理 Pydantic 契约（创建/更新/列表/详情/删除）

from datetime import datetime
from typing import List, Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class BindingGroupSaveRequest(CSTBaseModel):
    """创建/更新绑定组（全量替换成员与群）。"""

    id: Optional[int] = Field(default=None, description="组 ID，None=新建")
    name: str = Field(..., description="绑定组名称")
    time_slot: str = Field(default="all", description="值班时段 day/evening/night/all")
    mode: str = Field(default="auto", description="负责模式 auto/exclusive/shared")
    is_active: bool = Field(default=True, description="是否启用")
    staff_ids: List[int] = Field(default_factory=list, description="成员员工 ID 列表（全量替换）")
    roomids: List[str] = Field(default_factory=list, description="群 ID 列表（全量替换）")


class BindingGroupListRequest(CSTBaseModel):
    """绑定组分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="按名称模糊过滤")
    time_slot: Optional[str] = Field(default=None, description="按时段过滤")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class BindingGroupMemberPublic(CSTBaseModel):
    """绑定组成员。"""

    staff_id: int
    staff_name: Optional[str] = None
    wx_user_id: Optional[str] = None


class BindingGroupRoomPublic(CSTBaseModel):
    """绑定组群。"""

    roomid: str
    room_name: Optional[str] = None


class BindingGroupPublic(CSTBaseModel):
    """绑定组响应（列表项）。"""

    id: int
    name: str
    time_slot: str
    mode: str
    is_active: bool
    member_count: int = 0
    room_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BindingGroupDetail(BindingGroupPublic):
    """绑定组详情（含成员与群）。"""

    members: List[BindingGroupMemberPublic] = Field(default_factory=list)
    rooms: List[BindingGroupRoomPublic] = Field(default_factory=list)


class BindingGroupListResponse(CSTBaseModel):
    """绑定组分页数据。"""

    items: List[BindingGroupPublic]
    page: int
    page_size: int
    total: int


class BindingGroupIdRequest(CSTBaseModel):
    """按 ID 查询/删除请求。"""

    id: int = Field(..., description="绑定组 ID")
