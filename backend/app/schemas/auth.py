#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: auth.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 认证相关 Pydantic 契约 (登录/注册/token)

from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.user import UserPublic


class LoginRequest(BaseModel):
    """登录请求"""

    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    password: str = Field(..., min_length=1, max_length=128, description="密码")


class RegisterRequest(BaseModel):
    """注册请求 (凭注册码)"""

    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    nickname: str = Field(..., min_length=1, max_length=64, description="昵称")
    password: str = Field(..., min_length=6, max_length=128, description="明文密码")
    registration_code: str = Field(..., min_length=1, max_length=64, description="注册码")
    email: Optional[str] = Field(default=None, max_length=255, description="邮箱")


class TokenResponse(BaseModel):
    """纯 token 响应"""

    access_token: str
    token_type: str = "bearer"


class LoginResponse(TokenResponse):
    """登录响应 (双 token + 设备标识 + 当前用户)"""

    refresh_token: str
    device_id: str
    user: UserPublic


class RefreshRequest(BaseModel):
    """刷新请求 (refresh_token)"""

    refresh_token: str = Field(..., min_length=1, max_length=1024, description="刷新令牌")


class RefreshResponse(BaseModel):
    """刷新响应 (新 access_token; refresh_token 在轮换时签发, 宽限复用时返回当前 active refresh)"""

    access_token: str
    refresh_token: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    """修改密码请求 (本人改密需 old_password; 管理员重置他人密码可不传 old_password)"""

    old_password: Optional[str] = Field(default=None, max_length=128, description="旧密码 (管理员重置他人时可不传)")
    new_password: str = Field(..., min_length=6, max_length=128, description="新密码")
    confirm_password: str = Field(..., min_length=1, max_length=128, description="确认新密码")


# 当前用户响应复用 UserPublic (见 user.py), GET /me 直接返回 UserPublic
