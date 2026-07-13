#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: user.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 用户相关 Pydantic 契约 (与 ORM 解耦)

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CSTBaseModel
from app.schemas.role import RoleBrief


class UserBrief(BaseModel):
    """用户摘要 (用于注册码响应中嵌套)"""

    id: int
    username: str

    model_config = ConfigDict(from_attributes=True)


class UserCreate(BaseModel):
    """用户创建请求 (管理员视角; password 为明文, 由 service 哈希)"""

    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    nickname: str = Field(..., min_length=1, max_length=64, description="昵称")
    password: str = Field(..., min_length=6, max_length=128, description="明文密码")
    email: Optional[str] = Field(default=None, max_length=255, description="邮箱")
    role_id: Optional[int] = Field(default=None, description="角色 id")


class UserUpdate(BaseModel):
    """用户更新请求 (用户名不可改, 不接受密码哈希明文)"""

    email: Optional[str] = Field(default=None, max_length=255, description="邮箱")
    role_id: Optional[int] = Field(default=None, description="角色 id")
    is_active: Optional[bool] = Field(default=None, description="是否启用")


class UserPublic(CSTBaseModel):
    """
    用户响应 (列表项/详情/当前用户)
    注意: 不含 password_hash 等敏感字段
    """

    id: int
    username: str
    nickname: str
    email: Optional[str] = None
    is_active: bool
    role_id: Optional[int] = None
    role: Optional[RoleBrief] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
