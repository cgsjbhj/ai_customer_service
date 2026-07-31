#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: department.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 部门主数据 Pydantic 契约（请求/响应）

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class DepartmentCreate(CSTBaseModel):
    """部门创建请求。"""

    name: str = Field(..., min_length=1, max_length=64, description="部门名称")
    code: Optional[str] = Field(default=None, max_length=32, description="部门代码")
    sort_order: int = Field(default=0, ge=0, description="展示排序")
    is_active: Optional[bool] = Field(default=True, description="是否启用")


class DepartmentUpdate(CSTBaseModel):
    """部门更新请求。"""

    id: int = Field(..., description="部门 ID")
    name: Optional[str] = Field(default=None, min_length=1, max_length=64, description="部门名称")
    code: Optional[str] = Field(default=None, max_length=32, description="部门代码")
    sort_order: Optional[int] = Field(default=None, ge=0, description="展示排序")
    is_active: Optional[bool] = Field(default=None, description="是否启用")


class DepartmentListRequest(CSTBaseModel):
    """部门分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="关键字（名称/代码）")
    is_active: Optional[bool] = Field(default=None, description="按启停过滤")
    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数")


class DepartmentPublic(CSTBaseModel):
    """部门响应。"""

    id: int
    name: str
    code: Optional[str] = None
    sort_order: int
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DepartmentListResponse(CSTBaseModel):
    """部门分页数据。"""

    items: list[DepartmentPublic]
    page: int
    page_size: int
    total: int


class DepartmentDeleteRequest(CSTBaseModel):
    """部门删除请求。"""

    id: int = Field(..., description="部门 ID")
