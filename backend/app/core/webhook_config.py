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

    def __init__(self, config: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        """
        初始化，从 settings 中读取 WEBHOOK_ROBOT_CONFIG 到只读映射

        并校验各 robotKey 的 robot_name 不互为前缀 (fail-fast), 防止 MentionParser 短名误剥。

        :param config: 可选注入的 robotKey 映射 (测试用), 默认取 settings.WEBHOOK_ROBOT_CONFIG
        :type config: Optional[Dict[str, Dict[str, Any]]]
        :return: None
        :rtype: None
        :raises ValueError: 存在互为前缀的 robot_name 时抛出
        """
        self._config: Dict[str, Dict[str, Any]] = config if config is not None else settings.WEBHOOK_ROBOT_CONFIG
        self._validate_robot_names()

    def _validate_robot_names(self) -> None:
        """
        校验各 robotKey 的 robot_name 不互为前缀 (fail-fast)

        任两个非空 robot_name 若互为前缀 (如 客服 / 客服小助手), 视为配置错误抛 ValueError,
        避免运行时 MentionParser 短名误剥。

        :return: None
        :rtype: None
        :raises ValueError: 存在互为前缀的 robot_name 时抛出
        """
        names = []
        for robot_key, entry in self._config.items():
            robot_name = (entry.get("robot_name") or "").strip()
            if robot_name:
                names.append((robot_key, robot_name))

        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                key_a, name_a = names[i]
                key_b, name_b = names[j]
                if name_a.startswith(name_b) or name_b.startswith(name_a):
                    raise ValueError(
                        f"WEBHOOK_ROBOT_CONFIG 中 robot_name 互为前缀: {key_a}({name_a}) 与 {key_b}({name_b})"
                    )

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
