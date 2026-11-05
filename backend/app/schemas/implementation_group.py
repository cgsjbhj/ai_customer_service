#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: implementation_group.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组 Pydantic 契约（请求/响应）

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class ImplementationGroupCreate(CSTBaseModel):
    """实施组创建请求。"""

    name: str = Field(..., min_length=1, max_length=128, description="实施组名称")
    is_active: Optional[bool] = Field(default=True, description="是否启用")
    staff_ids: list[int] = Field(default_factory=list, description="成员员工 ID 列表（可跨部门多选）")


class ImplementationGroupUpdate(CSTBaseModel):
    """实施组更新请求（staff_ids 提交即全量替换成员）。"""

    id: int = Field(..., description="实施组 ID")
    name: Optional[str] = Field(default=None, min_length=1, max_length=128, description="实施组名称")
    is_active: Optional[bool] = Field(default=None, description="是否启用")
    staff_ids: Optional[list[int]] = Field(default=None, description="成员员工 ID 列表（全量替换）")


class ImplementationGroupListRequest(CSTBaseModel):
    """实施组分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="关键字（组名）")
    is_active: Optional[bool] = Field(default=None, description="按启停过滤")
    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数")


class ImplementationGroupMemberPublic(CSTBaseModel):
    """实施组成员明细。"""

    staff_id: int
    staff_name: Optional[str] = None
    wx_user_id: Optional[str] = None


class ImplementationGroupPublic(CSTBaseModel):
    """实施组响应（含成员明细）。"""

    id: int
    name: str
    is_active: bool
    created_at: datetime
    members: list[ImplementationGroupMemberPublic] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class ImplementationGroupListResponse(CSTBaseModel):
    """实施组分页数据。"""

    items: list[ImplementationGroupPublic]
    page: int
    page_size: int
    total: int


class ImplementationGroupDeleteRequest(CSTBaseModel):
    """实施组删除请求。"""

    id: int = Field(..., description="实施组 ID")
