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
    ReportPushConfigResponse,
    ReportPushSaveRequest,
    ReportTimeoutConfigResponse,
    ReportTimeoutThresholdSaveRequest,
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
    """保存超时提醒配置（阈值 60-3600 秒即 1-60 分钟, 越界返回业务错误; 记录变更人, 下一轮扫描生效）。"""
    config = await SystemConfigService(db).save_reply_timeout(
        enabled=req.enabled,
        threshold_seconds=req.threshold_seconds,
        updated_by=user.username,
    )
    await db.commit()
    return success(ReplyTimeoutConfigResponse(enabled=config.enabled, threshold_seconds=config.threshold_seconds))


@router.post("/system-configs/report-push/get")
async def get_report_push_config(db: AsyncSession = Depends(get_db)) -> ApiResponse[ReportPushConfigResponse]:
    """报告推送生效配置（开关 + 接收人, 未配置回落环境变量）。"""
    config = await SystemConfigService(db).get_report_push_config()
    return success(ReportPushConfigResponse(enabled=config.enabled, receivers=config.receivers))


@router.post("/system-configs/report-push/save")
async def save_report_push_config(
    req: ReportPushSaveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[ReportPushConfigResponse]:
    """保存报告推送配置（接收人须为在职员工, 非法整体拒绝; 下一轮推送任务生效）。"""
    config = await SystemConfigService(db).save_report_push(
        enabled=req.enabled,
        receivers=req.receivers,
        updated_by=user.username,
    )
    await db.commit()
    return success(ReportPushConfigResponse(enabled=config.enabled, receivers=config.receivers))


@router.post("/system-configs/timeout-rules/get")
async def get_timeout_rules(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """读超时规则集与自定义白名单（未配置返回空列表 = 全员默认档）。"""
    rules, whitelist = await SystemConfigService(db).get_timeout_rules()
    return success({"rules": rules, "whitelist": whitelist})


@router.post("/system-configs/report-timeout/get")
async def get_report_timeout_config(db: AsyncSession = Depends(get_db)) -> ApiResponse[ReportTimeoutConfigResponse]:
    """日报超时统计生效配置（全局阈值 + 分档规则, 未配置回落 900/空；与提醒配置相互独立）。"""
    config = await SystemConfigService(db).get_report_timeout_config()
    return success(ReportTimeoutConfigResponse(threshold_seconds=config.threshold_seconds, rules=config.rules))


@router.post("/system-configs/report-timeout/save")
async def save_report_timeout_threshold(
    req: ReportTimeoutThresholdSaveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[ReportTimeoutConfigResponse]:
    """保存日报超时全局阈值（60-3600 秒即 1-60 分钟, 越界返回业务错误; 记录变更人, 下一时段报告生效）。"""
    await SystemConfigService(db).save_report_timeout_threshold(
        threshold_seconds=req.threshold_seconds,
        updated_by=user.username,
    )
    await db.commit()
    config = await SystemConfigService(db).get_report_timeout_config()
    return success(ReportTimeoutConfigResponse(threshold_seconds=config.threshold_seconds, rules=config.rules))


@router.post("/system-configs/report-timeout/rules/save")
async def save_report_timeout_rules(
    req: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """保存日报超时分档规则集（整体替换；结构校验与提醒规则同构, 值班/通知对象不支持; 热生效）。"""
    rules = await SystemConfigService(db).save_report_timeout_rules(
        rules=req.get("rules", []),
        updated_by=user.username,
    )
    await db.commit()
    return success({"rules": rules})


@router.post("/system-configs/timeout-rules/save")
async def save_timeout_rules(
    req: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """保存超时规则集与白名单（整体替换；在职/阈值/模式校验非法整体拒绝；热生效）。"""
    rules, whitelist = await SystemConfigService(db).save_timeout_rules(
        rules=req.get("rules", []),
        whitelist=req.get("whitelist", []),
        updated_by=user.username,
    )
    await db.commit()
    return success({"rules": rules, "whitelist": whitelist})


@router.post("/system-configs/timeout-admin-group/get")
async def get_admin_group(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """管理群推送配置（开关 + webhook 地址）。"""
    return success(await SystemConfigService(db).get_admin_group_config())


@router.post("/system-configs/timeout-admin-group/save")
async def save_admin_group(
    req: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """保存管理群推送配置（地址 https:// 校验；热生效）。"""
    value = await SystemConfigService(db).save_admin_group_config(
        enabled=bool(req.get("enabled", False)),
        webhook_url=str(req.get("webhook_url", "") or ""),
        updated_by=user.username,
    )
    await db.commit()
    return success(value)
