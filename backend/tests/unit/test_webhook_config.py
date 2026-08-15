#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_config.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: WebhookConfig robot_name 前缀校验单元测试

import pytest

from app.core.webhook_config import WebhookConfig


class TestWebhookConfigRobotName:
    """robot_name 不互为前缀校验 (fail-fast)"""

    def test_single_robot_no_error(self) -> None:
        """单个机器人不抛错"""
        WebhookConfig({"key_a": {"robot_name": "客服小助手"}})

    def test_distinct_names_no_error(self) -> None:
        """互不为前缀的多个机器人不抛错"""
        WebhookConfig(
            {
                "key_a": {"robot_name": "客服小助手"},
                "key_b": {"robot_name": "售前咨询"},
            }
        )

    def test_prefix_names_raise(self) -> None:
        """互为前缀的 robot_name 抛 ValueError"""
        config = {
            "key_a": {"robot_name": "客服"},
            "key_b": {"robot_name": "客服小助手"},
        }
        with pytest.raises(ValueError):
            WebhookConfig(config)

    def test_prefix_names_reverse_order_raise(self) -> None:
        """前缀关系与配置顺序无关 (反向也抛)"""
        config = {
            "key_a": {"robot_name": "客服小助手"},
            "key_b": {"robot_name": "客服"},
        }
        with pytest.raises(ValueError):
            WebhookConfig(config)

    def test_empty_robot_name_skipped(self) -> None:
        """空 robot_name 不参与校验"""
        WebhookConfig(
            {
                "key_a": {"robot_name": ""},
                "key_b": {"robot_name": "客服"},
            }
        )

    def test_missing_robot_name_skipped(self) -> None:
        """缺失 robot_name 字段不参与校验"""
        WebhookConfig(
            {
                "key_a": {"agent_id": "customer_service"},
                "key_b": {"robot_name": "客服"},
            }
        )
