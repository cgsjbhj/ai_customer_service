#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: llm_client.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: LLM 客户端单例 (按 (base_url, model) 分实例, 懒加载 + 自动重试, 对标 RedisClient)

import asyncio
import functools
import threading
from typing import Any, Callable, Dict, Optional, Tuple

import openai
from langchain_openai import ChatOpenAI

from app.core.config import settings
from utils.logger_setup import logger

# ---- 全局配置快照 (模块导入时从 settings 读取一次, 与 redis.py 读取方式一致) ----
_LLM_BASE_URL = settings.LLM_BASE_URL
_LLM_MODEL = settings.LLM_MODEL
_LLM_API_KEY = settings.LLM_API_KEY
_LLM_REQUEST_TIMEOUT = settings.LLM_REQUEST_TIMEOUT


def _async_retry_decorator(func: Callable[..., Any]):
    """
    LLM 异步自动重试装饰器

    对可恢复错误自动重试: APITimeoutError / APIConnectionError / APIStatusError(status_code>=500);
    非可恢复错误 (如 4xx) 立即抛出不重试。

    :param func: 被装饰的异步方法
    :type func: Callable
    :return: 带重试逻辑的异步包装函数
    :rtype: Callable
    """

    @functools.wraps(func)
    async def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        """
        带重试逻辑的异步包装函数

        重试行为: 循环执行 func 至多 (self.retry_times + 1) 次。遇可恢复错误
        (APITimeoutError / APIConnectionError / 5xx) 按 self.retry_interval 间隔重试;
        非可恢复 4xx 立即抛出; 全部重试耗尽后抛出最后一次异常。

        注: 当前 LLMClient.ainvoke 未使用本装饰器, 重试由 SDK 层 ChatOpenAI.max_retries
        提供; 本装饰器保留作为未来扩展点 (应用层叠加额外重试策略时可复用)。

        :param self: 被装饰方法的宿主实例 (LLMClient)
        :type self: Any
        :param args: 透传的位置参数
        :type args: Any
        :param kwargs: 透传的关键字参数
        :type kwargs: Any
        :return: func 的执行结果
        :rtype: Any
        """
        for i in range(self.retry_times + 1):
            try:
                return await func(self, *args, **kwargs)
            except openai.APIStatusError as e:
                if e.status_code < 500:
                    raise
                if i == self.retry_times:
                    logger.error(f"LLM 调用失败, 已达最大重试次数 (status={e.status_code}): {e}")
                    raise
                logger.warning(f"LLM 服务端错误 (status={e.status_code}), 第 {i + 1} 次重试: {e}")
                await asyncio.sleep(self.retry_interval)
            except (openai.APITimeoutError, openai.APIConnectionError) as e:
                if i == self.retry_times:
                    logger.error(f"LLM 调用失败, 已达最大重试次数: {e}")
                    raise
                logger.warning(f"LLM 连接异常, 第 {i + 1} 次重试: {e}")
                await asyncio.sleep(self.retry_interval)

    return wrapper


class LLMClient:
    """
    异步 LLM 客户端单例 (按 (base_url, model, request_timeout) 分实例)

    单例标识: (base_url, model, request_timeout)
    构造时仅存储配置参数, ChatOpenAI 实例在首次 ainvoke / get_client 时懒加载,
    重试由 SDK 层 ChatOpenAI.max_retries 提供 (默认 2, 覆盖超时/连接/5xx 可恢复错误).

    超时覆盖: 不要使用 ``ChatOpenAI.bind(request_timeout=...)`` —— 该 kwarg 在
    langchain-openai 各版本间行为不一致 (多数版本会塞进 model_kwargs 当成请求体字段
    而非 HTTP 超时). 唯一支持的超时覆盖路径是 ``with_request_timeout(seconds)``,
    它会返回一个按新 timeout 解析出的 LLMClient 单例.

    用法:
        client = await get_llm_client()                              # 默认超时
        client = LLMClient(base_url, model, ...)                     # 直接实例化 (懒加载)
        client = (await get_llm_client()).with_request_timeout(130)  # 自定义超时
    """

    _instances: Dict[Tuple[str, str], "LLMClient"] = {}
    _instance_lock = threading.Lock()

    def __new__(
        cls,
        base_url: str,
        model: str,
        api_key: Optional[str] = None,
        request_timeout: Optional[int] = None,
        retry_times: int = 2,
        retry_interval: int = 2,
    ) -> "LLMClient":
        """
        按 (base_url, model, request_timeout) 去重的单例构造 (threading.Lock 双重检查)。

        单例 key 包含 request_timeout 维度：调用方若需要不同的 HTTP 超时，
        会得到各自独立的 LLMClient / ChatOpenAI 实例，避免共享实例导致超时语义混乱。
        ``request_timeout=None`` 时按 ``settings.LLM_REQUEST_TIMEOUT`` 解析后参与去重，
        使「未显式传」与「显式传默认值」的调用方共享同一实例。

        :param base_url: LLM API 端点地址
        :type base_url: str
        :param model: 模型名称
        :type model: str
        :param api_key: API 密钥
        :type api_key: Optional[str]
        :param request_timeout: 单次请求超时 (秒)，None 时取 settings.LLM_REQUEST_TIMEOUT
        :type request_timeout: Optional[int]
        :param retry_times: 可恢复错误重试次数 (保留参数，重试由 SDK 提供)
        :type retry_times: int
        :param retry_interval: 重试间隔 (秒)
        :type retry_interval: int
        :return: LLMClient 单例实例
        :rtype: LLMClient
        """
        resolved_timeout = request_timeout if request_timeout is not None else settings.LLM_REQUEST_TIMEOUT
        key = (base_url, model, resolved_timeout)
        if key not in cls._instances:
            with cls._instance_lock:
                if key not in cls._instances:
                    logger.info(
                        f"创建 LLMClient 实例: base_url={base_url}, model={model}, request_timeout={resolved_timeout}"
                    )
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instances[key] = instance
        return cls._instances[key]

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        request_timeout: Optional[int] = None,
        retry_times: int = 2,
        retry_interval: int = 2,
    ):
        """
        初始化 LLM 客户端配置 (仅存储参数, 不创建 ChatOpenAI)

        :param base_url: LLM API 端点地址
        :type base_url: str
        :param model: 模型名称
        :type model: str
        :param api_key: API 密钥
        :type api_key: str
        :param request_timeout: 单次请求超时 (秒), 默认取 settings.LLM_REQUEST_TIMEOUT
        :type request_timeout: Optional[int]
        :param retry_times: 可恢复错误自动重试次数, 默认 2
        :type retry_times: int
        :param retry_interval: 重试间隔 (秒), 默认 2
        :type retry_interval: int
        :return: None
        :rtype: None
        """
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self._base_url = base_url
        self._model = model
        self._api_key = api_key
        self._request_timeout = request_timeout if request_timeout is not None else settings.LLM_REQUEST_TIMEOUT
        self.retry_times = retry_times
        self.retry_interval = retry_interval

        self._client: Optional[ChatOpenAI] = None
        self._init_lock = asyncio.Lock()

    def _build_client(self) -> ChatOpenAI:
        """
        构造底层 ChatOpenAI 实例

        :return: ChatOpenAI 客户端实例
        :rtype: ChatOpenAI
        """
        return ChatOpenAI(
            model=self._model,
            api_key=self._api_key,
            base_url=self._base_url,
            request_timeout=self._request_timeout,
            # 显式输出上限：避免 provider 默认 max_tokens 截断长结构化输出（DeepSeek 截断会引发 JSON 解析失败）
            max_tokens=settings.LLM_MAX_TOKENS,
            # SDK 层提供重试 (max_retries=2), 覆盖 get_llm().ainvoke 等直连调用方,
            # 避免绕过 LLMClient.ainvoke 装饰器时零重试 (DeepSeek 超时场景)
            max_retries=2,
        )

    def get_client(self) -> ChatOpenAI:
        """
        获取底层 ChatOpenAI 实例 (同步懒加载)

        :return: ChatOpenAI 客户端实例
        :rtype: ChatOpenAI
        """
        if self._client is None:
            self._client = self._build_client()
            logger.info(f"ChatOpenAI 客户端初始化成功: model={self._model}")
        return self._client

    def with_request_timeout(self, seconds: int) -> "LLMClient":
        """
        返回按指定超时解析出的 LLMClient 单例 (共享 base_url/model/api_key).

        用于单次调用场景需要覆盖默认 ``settings.LLM_REQUEST_TIMEOUT`` 的情况.
        ``seconds`` 会作为单例 key 的第三维参与去重, 相同 seconds 返回同一实例,
        不同 seconds 返回不同实例 (各自持有独立的 ChatOpenAI).

        本方法是项目内唯一支持的超时覆盖路径. 禁止使用
        ``ChatOpenAI.bind(request_timeout=...)`` —— 它跨 langchain-openai 版本不稳定.

        :param seconds: 单次请求超时 (秒)
        :type seconds: int
        :return: 配置了新 timeout 的 LLMClient 单例
        :rtype: LLMClient
        """
        return LLMClient(
            base_url=self._base_url,
            model=self._model,
            api_key=self._api_key,
            request_timeout=seconds,
            retry_times=self.retry_times,
            retry_interval=self.retry_interval,
        )

    async def _init_client(self) -> None:
        """
        初始化底层 ChatOpenAI 实例 (懒加载, asyncio.Lock 双重检查)

        :return: None
        :rtype: None
        """
        if self._client is not None:
            return
        async with self._init_lock:
            if self._client is not None:
                return
            self._client = self._build_client()
            logger.info(f"ChatOpenAI 客户端初始化成功: model={self._model}")

    async def ainvoke(self, messages: Any) -> Any:
        """
        调用 LLM 模型

        重试由 SDK 层 ChatOpenAI.max_retries 提供 (默认 2), 应用层不再叠加装饰器,
        避免双重重试层; 同时覆盖 get_llm() 直连调用方 (绕过本方法仍由 SDK 重试兜底).

        :param messages: ChatOpenAI 接受的 messages 列表 (SystemMessage/HumanMessage 等)
        :type messages: Any
        :return: LLM 返回结果 (AIMessage)
        :rtype: Any
        """
        client = self.get_client()  # 懒加载底层客户端 (与 get_llm() 同一路径)
        return await client.ainvoke(messages)


# ---- 模块级单例访问入口 ----

_instances: Dict[Tuple[str, str], LLMClient] = {}
_instance_factory_lock = threading.Lock()


def _get_singleton() -> LLMClient:
    """
    同步获取 LLMClient 单例 (仅存储参数, 不初始化底层客户端)

    :return: LLMClient 实例
    :rtype: LLMClient
    """
    key = (_LLM_BASE_URL, _LLM_MODEL)
    if key not in _instances:
        with _instance_factory_lock:
            if key not in _instances:
                logger.info(f"初始化 LLMClient: base_url={_LLM_BASE_URL}, model={_LLM_MODEL}")
                _instances[key] = LLMClient(
                    base_url=_LLM_BASE_URL,
                    model=_LLM_MODEL,
                    api_key=_LLM_API_KEY,
                    request_timeout=_LLM_REQUEST_TIMEOUT,
                )
    return _instances[key]


async def get_llm_client() -> LLMClient:
    """
    获取 LLMClient 单例 (带自动重试、超时配置), 并确保底层客户端已初始化

    :return: LLMClient 实例
    :rtype: LLMClient
    """
    client = _get_singleton()
    await client._init_client()
    return client


def get_llm() -> Any:
    """
    兼容函数: 获取底层 ChatOpenAI 实例 (同步, 懒加载)

    返回的 ChatOpenAI 已配置 request_timeout 且 SDK 层 max_retries=2 (重试由 SDK 提供,
    覆盖 get_llm().ainvoke 直连调用方), 与 get_llm_client() 共享同一 LLMClient 单例.

    :return: ChatOpenAI 客户端实例 (兼容 DeepSeek 等 OpenAI API 格式)
    :rtype: Any
    """
    return _get_singleton().get_client()
