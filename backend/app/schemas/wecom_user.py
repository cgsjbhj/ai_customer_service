#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_user.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户 Pydantic 契约（请求/响应）

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CSTBaseModel


class WecomUserItem(CSTBaseModel):
    """
    外部用户列表单项

    :ivar id: 主键
    :ivar wx_user_id: 企微用户 ID
    :ivar user_type: 用户类型（1=机器人，2=员工，3=客户，4=未知）
    :ivar group_name: 所在群名称
    :ivar name: 用户名称
    :ivar group_id: 租户 ID
    :ivar join_time: 加入时间（13 位毫秒时间戳）
    :ivar created_at: 创建时间
    :ivar updated_at: 更新时间
    """

    id: int
    wx_user_id: str
    user_type: int
    group_name: str
    name: str
    group_id: int
    join_time: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WecomUserListResponse(BaseModel):
    """
    外部用户列表响应（含分页信息，包在 data 内供前端精确分页）

    :ivar items: 当前页用户列表
    :ivar total: 总记录数（非过滤后的总页数）
    :ivar page: 当前页码
    :ivar page_size: 每页条数
    """

    items: List[WecomUserItem]
    total: int
    page: int
    page_size: int


class WecomUserListRequest(BaseModel):
    """
    外部用户列表查询请求

    :ivar page: 页码，从 1 开始
    :ivar page_size: 每页条数（受 MAX_PAGE_SIZE 约束）
    :ivar user_type: 用户类型精确过滤（可选）
    :ivar name: 用户名称模糊搜索（可选）
    :ivar group_name: 群名称模糊搜索（可选）
    :ivar group_id: 租户 ID 精确过滤（可选）
    """

    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数")
    user_type: Optional[int] = Field(default=None, description="用户类型精确过滤")
    name: Optional[str] = Field(default=None, description="用户名称模糊搜索")
    group_name: Optional[str] = Field(default=None, description="群名称模糊搜索")
    group_id: Optional[int] = Field(default=None, description="租户 ID 精确过滤")


class WecomUserUpdateRequest(BaseModel):
    """
    外部用户编辑请求

    :ivar id: 主键（必填）
    :ivar user_type: 用户类型（可选）
    :ivar name: 用户名称（可选）
    :ivar group_id: 租户 ID（可选）
    """

    id: int = Field(..., description="外部用户 id")
    user_type: Optional[int] = Field(default=None, description="用户类型")
    name: Optional[str] = Field(default=None, description="用户名称")
    group_id: Optional[int] = Field(default=None, description="租户 ID")


class DeleteRequest(BaseModel):
    """
    删除请求

    :ivar id: 主键（必填）
    """

    id: int = Field(..., description="记录 id")
