#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_llm.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: get_llm 单元测试 — 验证 ChatOpenAI 客户端构造参数 (含 request_timeout 防止消费者 worker hang)

from unittest.mock import patch

import pytest

from app.agents.llm import get_llm
from app.core import llm_client
from app.core.config import settings


@pytest.fixture(autouse=True)
def _cleanup_llm_instances() -> None:
    """每个测试后清理 LLMClient 单例缓存, 避免跨测试污染"""
    yield
    llm_client.LLMClient._instances.clear()
    llm_client._instances.clear()


@patch("app.core.llm_client.ChatOpenAI")
def test_get_llm_passes_all_settings_including_timeout(mock_chat_cls) -> None:
    """
    get_llm 透传 model/api_key/base_url + request_timeout (后者防止 LLM API hang 卡死消费者 worker)

    :param mock_chat_cls: 替换 ChatOpenAI 构造 (不真实连 API)
    :type mock_chat_cls: MagicMock
    :return: None
    :rtype: None
    """
    get_llm()

    kwargs = mock_chat_cls.call_args.kwargs
    assert kwargs["model"] == settings.LLM_MODEL
    assert kwargs["api_key"] == settings.LLM_API_KEY
    assert kwargs["base_url"] == settings.LLM_BASE_URL
    assert kwargs["request_timeout"] == settings.LLM_REQUEST_TIMEOUT
