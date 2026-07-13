#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registration_code.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 注册码相关 Pydantic 契约 (与 ORM 解耦)

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CSTBaseModel


class RegistrationCodeCreate(BaseModel):
    """注册码创建请求 (code 留空则由 service 生成唯一码)"""

    code: Optional[str] = Field(default=None, max_length=64, description="注册码, 留空自动生成")
    quantity: int = Field(default=..., gt=0, description="可用次数")


class RegistrationCodeUpdate(BaseModel):
    """注册码更新请求 (预留)"""


class RegistrationCodePublic(CSTBaseModel):
    """注册码响应 (列表项/详情)"""

    id: int
    code: str
    quantity: int
    status: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
