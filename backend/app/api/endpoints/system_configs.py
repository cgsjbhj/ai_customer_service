#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_configs.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置端点（通用键值读取 + 超时提醒配置读写，全部 POST 受认证保护）

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.schemas.system_config import (
    ReplyTimeoutConfigResponse,
    ReplyTimeoutSaveRequest,
    SystemConfigGetRequest,
    SystemConfigValueResponse,
)
from app.services.system_config_service import SystemConfigService

router = APIRouter(tags=["system-configs"])


@router.post("/system-configs/get")
async def get_config(
    req: SystemConfigGetRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[SystemConfigValueResponse]:
    """通用配置读取（未配置返回 value=null, 不报错）。"""
    value = await SystemConfigService(db).get_value(req.key)
    return success(SystemConfigValueResponse(key=req.key, value=value))


@router.post("/system-configs/reply-timeout/get")
async def get_reply_timeout_config(db: AsyncSession = Depends(get_db)) -> ApiResponse[ReplyTimeoutConfigResponse]:
    """超时提醒生效配置（开关 + 阈值, 未配置回落默认）。"""
    config = await SystemConfigService(db).get_reply_timeout_config()
    return success(ReplyTimeoutConfigResponse(enabled=config.enabled, threshold_seconds=config.threshold_seconds))


@router.post("/system-configs/reply-timeout/save")
async def save_reply_timeout_config(
    req: ReplyTimeoutSaveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[ReplyTimeoutConfigResponse]:
    """保存超时提醒配置（阈值 60-3600 秒, 越界返回业务错误; 记录变更人, 下一轮扫描生效）。"""
    config = await SystemConfigService(db).save_reply_timeout(
        enabled=req.enabled,
        threshold_seconds=req.threshold_seconds,
        updated_by=user.username,
    )
    await db.commit()
    return success(ReplyTimeoutConfigResponse(enabled=config.enabled, threshold_seconds=config.threshold_seconds))
