#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: urls.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 路由注册聚合 — 所有路由在此统一注册，main.py 只调用 register_urls(app)

from fastapi import Depends, FastAPI

from app.api.deps import get_current_user
from app.api.endpoints import auth, chat_ws, conversations, health, report_share_page

# 业务路由（不含 auth，由 api_router 承载并受全局认证保护）
from app.api.router import router as api_router


def register_urls(app: FastAPI) -> None:
    """
    注册所有路由
    规则:
      - health.router / auth.router 免认证
      - api_router（除 auth 外的所有业务路由）加全局 Depends(get_current_user)

    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """
    # 健康检查 (免认证)
    app.include_router(health.router, tags=["health"])

    # 认证 (免认证 — login/register 无需登录)
    # /me /change-password 等需认证的路由在各自 handler 内部使用 Depends(get_current_user)
    app.include_router(auth.router)

    # 对话 WebSocket (免全局认证 — 鉴权在 msgpack 消息体内完成, 见 chat_ws 鉴权状态机)
    app.include_router(chat_ws.router)

    # 对话 REST (含 webhook 匿名模式 — send_message 端点自管认证, 其余端点各带 Depends(get_current_user))
    app.include_router(conversations.router)

    # 报告分享页渲染 (免认证 — 企微浏览器点开链接直连, token 自鉴权, 页面型 GET 例外)
    app.include_router(report_share_page.router)

    # 业务路由 (全局认证 — 除 auth 外所有端点必须先登录)
    app.include_router(api_router, dependencies=[Depends(get_current_user)])
