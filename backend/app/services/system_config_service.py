#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config_service.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置服务 — 超时提醒配置项读写（默认回落 + 值域校验）；
#        读侧由周期任务每轮现读（免缓存, 改完即生效）

from dataclasses import dataclass
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.repositories.system_config import SystemConfigRepository

# ── 超时提醒配置键（spec: system-config「超时配置项」） ──
KEY_ENABLED = "reply_timeout.enabled"
KEY_THRESHOLD = "reply_timeout.threshold_seconds"
KEY_ROOM_OVERRIDES = "reply_timeout.room_overrides"

# 代码内置默认：开关默认关闭（上线安全），阈值 900s（用户锁定口径）
DEFAULT_ENABLED = False
DEFAULT_THRESHOLD_SECONDS = 900
# 阈值值域：下限防误配为 0/负数, 上限与回合 TTL(6h) 联动留 6 倍余量
THRESHOLD_MIN_SECONDS = 60
THRESHOLD_MAX_SECONDS = 3600


@dataclass
class ReplyTimeoutConfig:
    """
    超时提醒生效配置（扫描任务每轮读取）。

    :ivar enabled: 提醒开关
    :ivar threshold_seconds: 超时阈值秒
    """

    enabled: bool
    threshold_seconds: int


class SystemConfigService:
    """动态配置业务层：键值读写 + 超时配置项的类型化封装与校验。"""

    def __init__(self, db: AsyncSession) -> None:
        self.repo = SystemConfigRepository(db)

    async def get_value(self, key: str, default: Any = None) -> Any:
        """
        读配置值（未配置回落默认）。

        :param key: 配置键
        :type key: str
        :param default: 回落默认值
        :type default: Any
        :return: 配置值或默认值
        :rtype: Any
        """
        return await self.repo.get_value(key, default)

    async def save_value(self, key: str, value: Any, updated_by: Optional[str] = None) -> Any:
        """
        写配置值（JSON 落库, 记录变更人）。

        :param key: 配置键
        :type key: str
        :param value: 配置值
        :type value: Any
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: 写入后的值
        :rtype: Any
        """
        return (
            await self.repo.upsert(key, value, updated_by),
            value,
        )[1]

    async def get_reply_timeout_config(self) -> ReplyTimeoutConfig:
        """
        读超时提醒生效配置（开关 + 阈值, 异常值回落默认）。

        :return: 生效配置
        :rtype: ReplyTimeoutConfig
        """
        enabled = await self.repo.get_value(KEY_ENABLED, DEFAULT_ENABLED)
        threshold = await self.repo.get_value(KEY_THRESHOLD, DEFAULT_THRESHOLD_SECONDS)
        if not isinstance(enabled, bool):
            enabled = DEFAULT_ENABLED
        if not isinstance(threshold, int) or isinstance(threshold, bool):
            threshold = DEFAULT_THRESHOLD_SECONDS
        if not THRESHOLD_MIN_SECONDS <= threshold <= THRESHOLD_MAX_SECONDS:
            threshold = DEFAULT_THRESHOLD_SECONDS
        return ReplyTimeoutConfig(enabled=enabled, threshold_seconds=threshold)

    async def save_reply_timeout(
        self,
        enabled: bool,
        threshold_seconds: int,
        updated_by: Optional[str] = None,
        room_overrides: Optional[Dict[str, int]] = None,
    ) -> ReplyTimeoutConfig:
        """
        写超时提醒配置（值域校验失败抛业务异常, 原值不变）。

        :param enabled: 提醒开关
        :type enabled: bool
        :param threshold_seconds: 超时阈值秒
        :type threshold_seconds: int
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :param room_overrides: 按群阈值覆盖（本期仅预留存储, 扫描不读取）
        :type room_overrides: Optional[Dict[str, int]]
        :return: 生效配置
        :rtype: ReplyTimeoutConfig
        :raises AppException: 阈值越界或开关类型非法
        """
        if not isinstance(enabled, bool):
            raise AppException(code=400, message="开关必须为布尔值", status_code=400)
        if (
            not isinstance(threshold_seconds, int)
            or isinstance(threshold_seconds, bool)
            or not (THRESHOLD_MIN_SECONDS <= threshold_seconds <= THRESHOLD_MAX_SECONDS)
        ):
            raise AppException(
                code=400,
                message=f"阈值需为 {THRESHOLD_MIN_SECONDS}-{THRESHOLD_MAX_SECONDS} 的整数（秒）",
                status_code=400,
            )
        await self.repo.upsert(KEY_ENABLED, enabled, updated_by)
        await self.repo.upsert(KEY_THRESHOLD, threshold_seconds, updated_by)
        if room_overrides is not None:
            await self.repo.upsert(KEY_ROOM_OVERRIDES, room_overrides, updated_by)
        return ReplyTimeoutConfig(enabled=enabled, threshold_seconds=threshold_seconds)
