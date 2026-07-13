#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: config.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 多环境配置加载, 通过真实环境变量 APP_ENV 决定加载 .env.{env} 文件

import os
from functools import lru_cache
from typing import List, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvType = Literal["development", "staging", "production"]

_VALID_ENVS = ("development", "staging", "production")


def _resolve_env() -> EnvType:
    """
    从真实环境变量读取并校验 APP_ENV
    :return: 合法的环境标识
    :rtype: EnvType
    :raises RuntimeError: APP_ENV 非法时抛出
    """
    raw = os.getenv("APP_ENV", "development")
    if raw not in _VALID_ENVS:
        valid_envs = "/".join(_VALID_ENVS)
        raise RuntimeError(f"APP_ENV 取值非法: {raw!r}, 必须是 {valid_envs} 之一")
    return raw  # type: ignore[return-value]


# APP_ENV 必须是真实环境变量, 不写进任何 .env 文件
APP_ENV: EnvType = _resolve_env()


class Settings(BaseSettings):
    """
    应用配置
    取值优先级: 真实环境变量 > .env.{APP_ENV} 文件 > 字段默认值
    """

    model_config = SettingsConfigDict(
        env_file=f".env.{APP_ENV}",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    # ---- 应用 ----
    APP_NAME: str = "GMCustomerService"
    ENV: EnvType = APP_ENV
    DEBUG: bool = APP_ENV == "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000

    # ---- 数据库 (asyncpg 驱动) ----
    DATABASE_URL: str = Field(default="REDACTED")

    # ---- Redis ----
    REDIS_URL: str = "redis://:foobared@127.0.0.1:6379/0"
    REDIS_DB: int = 0

    # ---- FastStream (Redis Streams 异步任务队列, 独立 DB 避免与业务缓存冲突) ----
    FASTSTREAM_REDIS_URL: str = "redis://:foobared@127.0.0.1:6379/1"

    # ---- 安全 ----
    SECRET_KEY: str = Field(...)  # 必填, 无默认值
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # ---- LLM ----
    LLM_API_KEY: str = Field(...)  # 必填, 无默认值
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"

    # ---- CORS ----
    CORS_ORIGINS: List[str] = ["http://localhost:5173"]

    @field_validator("SECRET_KEY", "LLM_API_KEY")
    @classmethod
    def _check_non_empty(cls, value: str) -> str:
        """
        校验敏感配置不能为空字符串
        :param value: 字段值
        :type value: str
        :return: 校验通过的原值
        :rtype: str
        :raises ValueError: 值为空时抛出
        """
        if not value or not value.strip():
            raise ValueError("不能为空字符串")
        return value


@lru_cache
def get_settings() -> Settings:
    """
    获取全局唯一配置实例 (单例, 整个进程只构造一次)
    :return: Settings 实例
    :rtype: Settings
    """
    return Settings()


settings = get_settings()
