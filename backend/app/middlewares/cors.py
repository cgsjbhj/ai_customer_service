#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: cors.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: CORS 中间件配置

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings


def setup_cors_middleware(app: FastAPI) -> None:
    """
    配置 CORS 中间件
    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
