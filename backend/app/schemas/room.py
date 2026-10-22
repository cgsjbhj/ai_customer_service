#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据 Pydantic 契约

from datetime import datetime
from typing import List, Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class RoomListRequest(CSTBaseModel):
    """群分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="关键字（群名/群 ID）")
    has_owner: Optional[bool] = Field(default=None, description="按是否已绑负责人过滤")
    page: int = Field(default=1, ge=1)
    # le=1000: 绑定组页下拉需一次拉全量选项 (前端 page_size=500), 100 太紧导致 422
    page_size: int = Field(default=20, ge=1, le=1000)


class RoomBindOwnerRequest(CSTBaseModel):
    """绑定/更新群负责人请求。"""

    roomid: str = Field(..., description="企微群 ID")
    owner_staff_id: Optional[int] = Field(default=None, description="负责人员工 ID（None=清除绑定）")


class RoomBindingsSaveRequest(CSTBaseModel):
    """保存群绑定请求（按群全量替换绑定集合，员工/部门混合；两列表均空=清空绑定）。"""

    roomid: str = Field(..., description="企微群 ID")
    staff_ids: List[int] = Field(default=[], description="绑定员工 ID 列表")
    department_ids: List[int] = Field(default=[], description="绑定部门 ID 列表")


class RoomBindingsGetRequest(CSTBaseModel):
    """查询群绑定明细请求。"""

    roomid: str = Field(..., description="企微群 ID")


class RoomBindingMemberPreview(CSTBaseModel):
    """部门绑定的在职成员预览项。"""

    staff_id: int
    staff_name: str
    wx_user_id: str


class RoomBindingItem(CSTBaseModel):
    """群绑定明细项（员工绑定 members 为空，部门绑定附带在职成员预览）。"""

    target_type: str = Field(..., description="绑定目标类型 staff/department")
    target_id: int = Field(..., description="员工 ID 或部门 ID")
    target_name: str = Field(..., description="员工姓名或部门名称")
    members: List[RoomBindingMemberPreview] = Field(default=[], description="部门绑定的在职成员预览")


class RoomBindingsResponse(CSTBaseModel):
    """群绑定明细响应。"""

    roomid: str
    items: List[RoomBindingItem]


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


class RoomImportRequest(CSTBaseModel):
    """群绑定批量导入请求（xlsx 字节 base64）。"""

    content_base64: str = Field(..., description="导入文件 xlsx 字节 base64")


class RoomImportResponse(CSTBaseModel):
    """群绑定批量导入结果。"""

    total_rows: int
    renamed: int = 0
    bound: int
    cleared: int
    unknown_roomids: List[str] = []
    unknown_staff_ids: List[str] = []


class RoomExportResponse(CSTBaseModel):
    """群绑定导出响应（xlsx 字节 base64）。"""

    filename: str
    content_base64: str
