#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 员工主数据 Pydantic 契约（请求/响应）

from datetime import date, datetime
from typing import Optional

from pydantic import ConfigDict, Field

from app.schemas.common import CSTBaseModel


class StaffCreate(CSTBaseModel):
    """员工创建请求。"""

    wx_user_id: str = Field(..., min_length=1, max_length=64, description="企微 userid")
    name: str = Field(..., min_length=1, max_length=64, description="员工姓名")
    department_id: Optional[int] = Field(default=None, description="所属部门 ID")
    is_active: Optional[bool] = Field(default=True, description="是否在职")
    employee_no: Optional[str] = Field(default=None, max_length=64, description="工号")
    joined_at: Optional[date] = Field(default=None, description="入职日期")
    remark: Optional[str] = Field(default=None, max_length=255, description="备注")


class StaffUpdate(CSTBaseModel):
    """员工更新请求。"""

    id: int = Field(..., description="员工 ID")
    wx_user_id: Optional[str] = Field(default=None, min_length=1, max_length=64, description="企微 userid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=64, description="员工姓名")
    department_id: Optional[int] = Field(default=None, description="所属部门 ID")
    is_active: Optional[bool] = Field(default=None, description="是否在职")
    employee_no: Optional[str] = Field(default=None, max_length=64, description="工号")
    joined_at: Optional[date] = Field(default=None, description="入职日期")
    remark: Optional[str] = Field(default=None, max_length=255, description="备注")


class StaffListRequest(CSTBaseModel):
    """员工分页列表请求。"""

    keyword: Optional[str] = Field(default=None, description="关键字（姓名/工号/企微 userid）")
    department_id: Optional[int] = Field(default=None, description="按部门过滤")
    is_active: Optional[bool] = Field(default=None, description="按在职状态过滤")
    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    # le=1000: 绑定组页下拉需一次拉全量选项 (前端 page_size=300), 100 太紧导致 422
    page_size: int = Field(default=20, ge=1, le=1000, description="每页条数")


class StaffPublic(CSTBaseModel):
    """员工响应。"""

    id: int
    wx_user_id: str
    name: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    is_active: bool
    employee_no: Optional[str] = None
    joined_at: Optional[date] = None
    remark: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StaffListResponse(CSTBaseModel):
    """员工分页数据。"""

    items: list[StaffPublic]
    page: int
    page_size: int
    total: int


class StaffDeleteRequest(CSTBaseModel):
    """员工删除请求。"""

    id: int = Field(..., description="员工 ID")
