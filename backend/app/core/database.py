#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: database.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: SQLAlchemy async engine 单例与请求级 session 依赖注入

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

# 全局唯一 engine (进程级共享, 构造昂贵, 禁每请求新建)
# 设置 PostgreSQL 会话时区为东八区, 统一时间存储与展示
engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    # 设置 echo=False, SQLAlchemy 日志由 utils.logging_intercept 的 InterceptHandler
    # 桥接到 loguru 统一输出, 避免 engine 原生 echo 与 InterceptHandler 双重打印
    echo=False,
    connect_args={"server_settings": {"TimeZone": "Asia/Shanghai"}},
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    提供请求级数据库 session, 请求结束自动关闭
    :return: 异步 session 生成器
    :rtype: AsyncGenerator[AsyncSession, None]
    """
    async with AsyncSessionLocal() as session:
        yield session
