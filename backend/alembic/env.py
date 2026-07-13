#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: env.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: Alembic 迁移环境 (async 改造, 从 app.settings 注入 URL, 导入 app.models 元数据)

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models  # noqa: F401  # 触发全部模型注册, 供 autogenerate 发现表
from alembic import context
from app.core.config import settings
from app.models.base import Base

# Alembic 配置对象
config = context.config

# 用应用配置覆盖 ini 中的数据库 URL
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# autogenerate 比对的目标元数据
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    离线模式: 仅根据 URL 生成 SQL, 不连接数据库
    :return: None
    :rtype: None
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """
    在给定连接上执行迁移
    :param connection: 数据库连接
    :type connection: Connection
    :return: None
    :rtype: None
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """
    在线模式的 async 实现: 创建临时 engine 并执行迁移
    :return: None
    :rtype: None
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """
    在线模式入口: 用 asyncio 驱动 async 迁移
    :return: None
    :rtype: None
    """
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
