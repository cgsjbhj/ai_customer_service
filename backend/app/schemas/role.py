#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: role.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 角色相关 Pydantic 契约 (与 ORM 解耦)

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CSTBaseModel


class RoleBrief(BaseModel):
    """角色摘要 (用于用户响应中嵌套)"""

    id: int
    name: str
    code: str
    is_admin: bool

    model_config = ConfigDict(from_attributes=True)


class RoleCreate(BaseModel):
    """角色创建请求"""

    name: str = Field(..., min_length=1, max_length=64, description="角色名称")
    code: str = Field(..., min_length=1, max_length=32, description="角色编码")
    description: Optional[str] = Field(default=None, max_length=255, description="角色描述")
    is_admin: Optional[bool] = Field(default=False, description="是否管理员角色")


class RoleUpdate(BaseModel):
    """角色更新请求 (编码不可改)"""

    name: Optional[str] = Field(default=None, min_length=1, max_length=64, description="角色名称")
    description: Optional[str] = Field(default=None, max_length=255, description="角色描述")
    is_admin: Optional[bool] = Field(default=False, description="是否管理员角色")


class RolePublic(CSTBaseModel):
    """角色响应 (列表项/详情)"""

    id: int
    name: str
    code: str
    description: Optional[str] = None
    is_admin: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
