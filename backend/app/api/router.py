#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: router.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 业务路由聚合 — auth 除外（auth 由 urls.py 单独挂载以绕过全局认证）

from fastapi import APIRouter

from app.api.endpoints import (
    binding_groups,
    binding_sync,
    chat_analysis_report,
    chat_record,
    departments,
    implementation_groups,
    knowledge,
    registration_codes,
    reply_timeout_events,
    roles,
    rooms,
    staff,
    system_configs,
    users,
    wecom_user,
)

# 业务 endpoint 均挂根路径无前缀; 新增路由需避开 /health /docs /openapi.json /redoc 等占用路径
# 注意: auth.router 不在本聚合中, 由 urls.py 单独挂载以绕过全局认证
#       conversations.router 不在本聚合中, 由 urls.py 单独挂载以支持 webhook 匿名模式
router = APIRouter()
router.include_router(binding_groups.router)
router.include_router(binding_sync.router)
router.include_router(chat_analysis_report.router)
router.include_router(chat_record.router)
router.include_router(departments.router)
router.include_router(implementation_groups.router)
router.include_router(knowledge.router)
router.include_router(registration_codes.router)
router.include_router(reply_timeout_events.router)
router.include_router(roles.router)
router.include_router(rooms.router)
router.include_router(staff.router)
router.include_router(system_configs.router)
router.include_router(users.router)
router.include_router(wecom_user.router)
