#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_config.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook robotKey 映射解析与查询
from typing import Any, Dict, Optional

from app.core.config import settings


class WebhookConfig:
    """robotKey → agent_id/send_source/adapter_config 映射解析器。"""

    def __init__(self) -> None:
        """
        初始化，从 settings 中读取 WEBHOOK_ROBOT_CONFIG 到只读映射
        :return: None
        :rtype: None
        """
        self._config: Dict[str, Dict[str, Any]] = settings.WEBHOOK_ROBOT_CONFIG

    def resolve(self, robot_key: str) -> Optional[Dict[str, Any]]:
        """
        查询 robotKey 对应配置
        :param robot_key: 外部系统的 robotKey
        :type robot_key: str
        :return: 映射配置，未命中时返回 None
        :rtype: Optional[Dict[str, Any]]
        """
        return self._config.get(robot_key)

    def get_agent_id(self, robot_key: str) -> Optional[str]:
        """
        获取 robotKey 对应的 agent_id
        :param robot_key: 外部系统的 robotKey
        :type robot_key: str
        :return: agent_id，未命中时返回 None
        :rtype: Optional[str]
        """
        entry = self._config.get(robot_key)
        return entry.get("agent_id") if entry else None

    def get_send_source(self, robot_key: str) -> Optional[int]:
        """
        获取 robotKey 对应的 send_source
        :param robot_key: 外部系统的 robotKey
        :type robot_key: str
        :return: send_source，未命中时返回 None
        :rtype: Optional[int]
        """
        entry = self._config.get(robot_key)
        return entry.get("send_source") if entry else None


webhook_config = WebhookConfig()
