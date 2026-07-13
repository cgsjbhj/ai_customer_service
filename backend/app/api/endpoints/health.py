#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: health.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 健康检查端点 (无需认证, 供探活/监控使用)

from fastapi import APIRouter
from pydantic import BaseModel

from app import __version__
from app.core.config import settings
from app.schemas.common import ApiResponse, success

router = APIRouter()


class HealthData(BaseModel):
    """
    健康检查数据载荷
    :ivar status: 健康状态, ok 表示存活
    :ivar env: 当前运行环境
    :ivar version: 应用版本
    """

    status: str
    env: str
    version: str


@router.get("/health", response_model=ApiResponse[HealthData])
async def health_check() -> ApiResponse[HealthData]:
    """
    健康检查
    :return: 统一响应包装的健康状态信息
    :rtype: ApiResponse[HealthData]
    """
    return success(HealthData(status="ok", env=settings.ENV, version=__version__))
