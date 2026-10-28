#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置契约 — 通用键值读取 + 超时提醒配置读写

from typing import Any, Optional

from pydantic import BaseModel, Field


class SystemConfigGetRequest(BaseModel):
    """通用配置读取请求。"""

    key: str = Field(description="配置键")


class SystemConfigValueResponse(BaseModel):
    """通用配置读取响应（未配置时 value 为 null）。"""

    key: str
    value: Optional[Any] = Field(description="配置值（JSON 解码, 未配置为 null）")


class ReplyTimeoutConfigResponse(BaseModel):
    """超时提醒生效配置。"""

    enabled: bool = Field(description="提醒开关")
    threshold_seconds: int = Field(description="超时阈值（秒）")


class ReplyTimeoutSaveRequest(BaseModel):
    """超时提醒配置保存请求。"""

    enabled: bool = Field(description="提醒开关")
    threshold_seconds: int = Field(description="超时阈值（秒, 60-3600）")
