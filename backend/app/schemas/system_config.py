#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置契约 — 通用键值读取 + 超时提醒配置读写

from typing import Any, List, Optional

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
    threshold_seconds: int = Field(description="超时阈值（秒，界面按分钟录入）")


class ReplyTimeoutSaveRequest(BaseModel):
    """超时提醒配置保存请求。"""

    enabled: bool = Field(description="提醒开关")
    threshold_seconds: int = Field(description="超时阈值（秒, 60-3600 即 1-60 分钟，界面按分钟录入）")


class ReportPushConfigResponse(BaseModel):
    """报告推送生效配置。"""

    enabled: bool = Field(description="推送开关")
    receivers: List[str] = Field(description="接收人 wx_user_id 列表（未配置回落环境变量值）")


class ReportPushSaveRequest(BaseModel):
    """报告推送配置保存请求。"""

    enabled: bool = Field(description="推送开关")
    receivers: List[str] = Field(description="接收人 wx_user_id 列表（须为在职员工）")


class ReportTimeoutConfigResponse(BaseModel):
    """日报超时统计生效配置（与提醒配置相互独立）。"""

    threshold_seconds: int = Field(description="全局默认阈值（秒，界面按分钟录入，未配置回落 900）")
    rules: List[Any] = Field(description="分人分档规则集（与提醒规则同构，无值班/通知对象）")


class ReportTimeoutThresholdSaveRequest(BaseModel):
    """日报超时全局阈值保存请求。"""

    threshold_seconds: int = Field(description="全局默认阈值（秒, 60-3600 即 1-60 分钟，界面按分钟录入）")
