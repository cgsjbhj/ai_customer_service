#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: report_push_service.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 报告推送统一出口 — 日报分享/月报共用：读控制中心动态配置（开关+接收人, 未配置回落环境变量）；
#        接收人已配置走按人寻址, 未配置且环境变量有标签则沿用标签通道（兼容上线不断流）。

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.wecom_app_client import get_wecom_client, send_markdown_to_configured
from app.services.system_config_service import SystemConfigService
from utils.logger_setup import logger


async def push_report_markdown(
    db: AsyncSession, content: str, label: str = "报告推送", *, ignore_enabled: bool = False
) -> bool:
    """
    按动态配置推送报告 markdown：开关关闭跳过；接收人非空按人寻址；
    接收人空且环境变量配置了标签时沿用标签通道（保持上线前行为）。

    :param db: 数据库会话（读 system_configs）
    :type db: AsyncSession
    :param content: markdown 内容
    :type content: str
    :param label: 日志标签（如 报告分享链接推送/月报分享链接推送）
    :type label: str
    :param ignore_enabled: 手动推送等显式动作置 True——跳过开关检查，仍走统一接收人解析
    :type ignore_enabled: bool
    :return: 是否推送成功（跳过/失败返回 False, 不抛异常）
    :rtype: bool
    """
    config = await SystemConfigService(db).get_report_push_config()
    if not config.enabled and not ignore_enabled:
        logger.info("{}跳过：推送开关关闭", label)
        return False
    if config.receivers:
        result: Any = await get_wecom_client().send_markdown(to_user=config.receivers, content=content)
    elif settings.WEWORK_BOT_TAGS:
        result = await send_markdown_to_configured(content)
    else:
        logger.warning("{}跳过：未配置接收人且无标签接收人", label)
        return False
    if result.ok:
        logger.info("{}成功: receivers={}", label, config.receivers or ["<tags>"])
        return True
    logger.warning("{}失败: errmsg={}", label, result.errmsg)
    return False
