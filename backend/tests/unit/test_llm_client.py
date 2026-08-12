#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_llm_client.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: LLMClient 单元测试 — 单例去重 / 懒初始化 / 委托直连 / SDK 层重试配置

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from app.core import llm_client as llm_client_module
from app.core.config import settings
from app.core.llm_client import LLMClient, get_llm, get_llm_client


@pytest.fixture(autouse=True)
def _cleanup_llm_instances() -> None:
    """每个测试后清理 LLMClient / 模块级单例缓存, 避免跨测试污染"""
    yield
    LLMClient._instances.clear()
    llm_client_module._instances.clear()


def _timeout_error() -> openai.APITimeoutError:
    """构造 APITimeoutError 异常实例"""
    return openai.APITimeoutError(request=httpx.Request("POST", "http://test"))


def _status_error(status_code: int) -> openai.APIStatusError:
    """构造指定 status_code 的 APIStatusError 异常实例"""
    return openai.APIStatusError(
        "llm error",
        response=httpx.Response(status_code, request=httpx.Request("POST", "http://test")),
        body=None,
    )


def _make_client(**kwargs: Any) -> LLMClient:
    """构造测试用 LLMClient (参数默认走 settings, 可覆盖)"""
    return LLMClient(
        base_url=kwargs.get("base_url", "https://test"),
        model=kwargs.get("model", "test-model"),
        api_key=kwargs.get("api_key", "test-key"),
        request_timeout=kwargs.get("request_timeout"),
        retry_times=kwargs.get("retry_times", 2),
        retry_interval=kwargs.get("retry_interval", 2),
    )


class TestSingleton:
    """LLMClient 单例去重 (按 (base_url, model))"""

    def test_same_config_returns_same_instance(self) -> None:
        """相同 (base_url, model) 返回同一实例"""
        client1 = _make_client()
        client2 = _make_client()
        assert client1 is client2

    def test_different_model_returns_different_instance(self) -> None:
        """不同 model 返回不同实例"""
        client1 = _make_client(model="model-a")
        client2 = _make_client(model="model-b")
        assert client1 is not client2

    def test_different_base_url_returns_different_instance(self) -> None:
        """不同 base_url 返回不同实例"""
        client1 = _make_client(base_url="https://a.test")
        client2 = _make_client(base_url="https://b.test")
        assert client1 is not client2


class TestLazyInit:
    """懒初始化: 构造不创建 ChatOpenAI, 首次调用才创建"""

    @patch("app.core.llm_client.ChatOpenAI")
    def test_instantiate_only_no_chat_client_created(self, mock_chat_cls: MagicMock) -> None:
        """仅实例化 (不 ainvoke) 时不创建 ChatOpenAI"""
        client = _make_client()
        assert client._client is None
        mock_chat_cls.assert_not_called()

    @patch("app.core.llm_client.ChatOpenAI")
    def test_get_client_lazily_creates_once(self, mock_chat_cls: MagicMock) -> None:
        """首次 get_client 创建 ChatOpenAI, 二次复用不再重建"""
        client = _make_client()
        llm1 = client.get_client()
        llm2 = client.get_client()
        assert llm1 is llm2
        assert llm1 is mock_chat_cls.return_value
        assert mock_chat_cls.call_count == 1

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_concurrent_first_ainvoke_initializes_once(self, mock_chat_cls: MagicMock) -> None:
        """并发首次 ainvoke 时 ChatOpenAI 仅构造一次"""
        mock_instance = MagicMock()
        mock_instance.ainvoke = AsyncMock(return_value="ok")
        mock_chat_cls.return_value = mock_instance

        client = _make_client()
        results = await asyncio.gather(client.ainvoke("a"), client.ainvoke("b"), client.ainvoke("c"))
        assert results == ["ok", "ok", "ok"]
        assert mock_chat_cls.call_count == 1


class TestDelegate:
    """ainvoke 直接委托底层 ChatOpenAI: 应用层不叠加重试 (重试由 SDK max_retries 提供)"""

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_ainvoke_delegates_to_underlying_client(self, mock_chat_cls: MagicMock) -> None:
        """ainvoke 直接委托底层 client.ainvoke, 仅调用一次, 无应用层重试包装"""
        mock_instance = MagicMock()
        mock_instance.ainvoke = AsyncMock(return_value="ok")
        mock_chat_cls.return_value = mock_instance

        client = _make_client()
        result = await client.ainvoke("msg")
        assert result == "ok"
        mock_instance.ainvoke.assert_called_once_with("msg")

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_ainvoke_raises_timeout_immediately(self, mock_chat_cls: MagicMock) -> None:
        """超时异常立即抛出 (应用层不重试, 由 SDK max_retries 兜底)"""
        mock_instance = MagicMock()
        mock_instance.ainvoke = AsyncMock(side_effect=_timeout_error())
        mock_chat_cls.return_value = mock_instance

        client = _make_client(retry_times=2, retry_interval=0)
        with pytest.raises(openai.APITimeoutError):
            await client.ainvoke("msg")
        assert mock_instance.ainvoke.call_count == 1

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_ainvoke_raises_5xx_immediately(self, mock_chat_cls: MagicMock) -> None:
        """5xx 异常立即抛出 (应用层不重试, 由 SDK max_retries 兜底)"""
        mock_instance = MagicMock()
        mock_instance.ainvoke = AsyncMock(side_effect=_status_error(500))
        mock_chat_cls.return_value = mock_instance

        client = _make_client(retry_times=2, retry_interval=0)
        with pytest.raises(openai.APIStatusError):
            await client.ainvoke("msg")
        assert mock_instance.ainvoke.call_count == 1


class TestTimeout:
    """请求超时配置透传"""

    @patch("app.core.llm_client.ChatOpenAI")
    def test_request_timeout_defaults_to_settings(self, mock_chat_cls: MagicMock) -> None:
        """默认 request_timeout 取自 settings.LLM_REQUEST_TIMEOUT"""
        client = _make_client()
        client.get_client()
        assert mock_chat_cls.call_args.kwargs["request_timeout"] == settings.LLM_REQUEST_TIMEOUT

    @patch("app.core.llm_client.ChatOpenAI")
    def test_request_timeout_override(self, mock_chat_cls: MagicMock) -> None:
        """显式传入的 request_timeout 覆盖默认值"""
        client = _make_client(request_timeout=120)
        client.get_client()
        assert mock_chat_cls.call_args.kwargs["request_timeout"] == 120

    @patch("app.core.llm_client.ChatOpenAI")
    def test_max_retries_enabled_in_sdk(self, mock_chat_cls: MagicMock) -> None:
        """ChatOpenAI max_retries=2 (SDK 层重试, 覆盖 get_llm().ainvoke 直连调用方)"""
        client = _make_client(retry_times=3)
        client.get_client()
        assert mock_chat_cls.call_args.kwargs["max_retries"] == 2


class TestWithRequestTimeout:
    """with_request_timeout: 按 (base_url, model, request_timeout) 维度去重"""

    def test_same_timeout_returns_same_instance(self) -> None:
        """相同 timeout 解析出同一 LLMClient 实例"""
        client = _make_client(request_timeout=100)
        derived = client.with_request_timeout(100)
        assert derived is client

    def test_different_timeout_returns_different_instance(self) -> None:
        """不同 timeout 返回不同实例（共享 base_url/model）"""
        client = _make_client(request_timeout=100)
        derived = client.with_request_timeout(200)
        assert derived is not client

    def test_explicit_default_equals_omitted(self) -> None:
        """显式传 settings.LLM_REQUEST_TIMEOUT 与省略参数返回同一实例"""
        client_default = _make_client()  # request_timeout=None → 解析为 settings 默认值
        client_explicit = _make_client(request_timeout=settings.LLM_REQUEST_TIMEOUT)
        assert client_default is client_explicit

    @patch("app.core.llm_client.ChatOpenAI")
    def test_with_request_timeout_propagates_to_chat_openai(self, mock_chat_cls: MagicMock) -> None:
        """with_request_timeout(N).get_client() 构造 ChatOpenAI 时 request_timeout=N"""
        client = _make_client(request_timeout=100)
        derived = client.with_request_timeout(250)
        derived.get_client()
        assert mock_chat_cls.call_args.kwargs["request_timeout"] == 250

    @patch("app.core.llm_client.ChatOpenAI")
    def test_each_timeout_gets_distinct_chat_openai(self, mock_chat_cls: MagicMock) -> None:
        """不同 timeout 各自构造独立的 ChatOpenAI（不共享底层 client）"""
        # 默认 mock_chat_cls.return_value 是单例，用 side_effect 让每次构造返回不同实例
        mock_chat_cls.side_effect = [MagicMock(name="chat-a"), MagicMock(name="chat-b")]
        client = _make_client(request_timeout=100)
        a = client.with_request_timeout(100).get_client()
        b = client.with_request_timeout(200).get_client()
        assert a is not b
        assert mock_chat_cls.call_count == 2


class TestFactories:
    """模块级工厂函数"""

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_get_llm_client_returns_singleton(self, mock_chat_cls: MagicMock) -> None:
        """get_llm_client 返回 LLMClient 单例且已初始化底层客户端"""
        client = await get_llm_client()
        assert isinstance(client, LLMClient)
        assert client._client is not None
        assert mock_chat_cls.call_count == 1

    @patch("app.core.llm_client.ChatOpenAI")
    async def test_get_llm_client_reuses_existing_singleton(self, mock_chat_cls: MagicMock) -> None:
        """重复调用 get_llm_client 复用同一实例, 不再重建 ChatOpenAI"""
        client1 = await get_llm_client()
        client2 = await get_llm_client()
        assert client1 is client2
        assert mock_chat_cls.call_count == 1

    @patch("app.core.llm_client.ChatOpenAI")
    def test_get_llm_returns_chat_openai(self, mock_chat_cls: MagicMock) -> None:
        """get_llm 兼容函数返回 ChatOpenAI 实例 (配置来自 settings)"""
        llm = get_llm()
        assert llm is mock_chat_cls.return_value
        kwargs = mock_chat_cls.call_args.kwargs
        assert kwargs["model"] == settings.LLM_MODEL
        assert kwargs["base_url"] == settings.LLM_BASE_URL
        assert kwargs["api_key"] == settings.LLM_API_KEY
        assert kwargs["request_timeout"] == settings.LLM_REQUEST_TIMEOUT
