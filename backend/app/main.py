#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: main.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: FastAPI 应用入口 (创建 app、lifespan、中间件注册、路由聚合、异常处理)

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI

from app import __version__
from app.core.config import settings
from app.core.database import engine
from app.core.exceptions import register_exception_handlers
from app.core.wecom_app_client import close_wecom_client
from app.middlewares import register_middlewares
from app.urls import register_urls
from utils.health_access_filter import setup_health_access_filter
from utils.logger_setup import logger

# 静音 uvicorn access 中 /health 探活日志 (k8s 高频探活刷屏, 无诊断价值)
setup_health_access_filter()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    应用生命周期管理
    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: 异步生成器
    :rtype: AsyncGenerator[None, None]
    """
    logger.info("启动应用: {}, 环境: {}, 版本: {}", settings.APP_NAME, settings.ENV, __version__)
    yield
    await engine.dispose()
    await close_wecom_client()
    logger.info("应用已关闭, 数据库连接池已释放")


def create_app() -> FastAPI:
    """
    创建并配置 FastAPI 应用
    :return: 已完成中间件/路由/异常处理挂载的 FastAPI 实例
    :rtype: FastAPI
    """
    app = FastAPI(
        title=settings.APP_NAME,
        version=__version__,
        lifespan=lifespan,
    )

    # 中间件
    register_middlewares(app)

    # 路由 (统一通过 urls.py 注册)
    register_urls(app)

    # 全局异常处理
    register_exception_handlers(app)

    return app


app = create_app()


if __name__ == "__main__":
    import sys

    import uvicorn

    # 调试器(debugpy)附加时关闭 reload, 否则 uvicorn fork 子进程会导致断点失效
    reload = settings.DEBUG and "debugpy" not in sys.modules
    uvicorn.run(
        "app.main:app",
        host=settings.APP_HOST,
        port=settings.APP_PORT,
        reload=reload,
    )
