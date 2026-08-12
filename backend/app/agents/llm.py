#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: llm.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: LLM 客户端封装骨架 — get_llm 从 app.core.llm_client 单例获取 (懒加载 + 自动重试)

from typing import Any

from app.core.llm_client import get_llm as _get_llm


def get_llm() -> Any:
    """
    获取 LLM 客户端实例 (从 app.core.llm_client 单例获取).

    超时覆盖: 本函数返回的 ChatOpenAI 已绑定 ``settings.LLM_REQUEST_TIMEOUT``.
    若调用方需要更长/更短的单次超时, 必须走::

        from app.core.llm_client import get_llm_client
        llm = (await get_llm_client()).with_request_timeout(seconds).get_client()

    **禁止** 使用 ``get_llm().bind(request_timeout=N)`` —— 该 kwarg 在 langchain-openai
    不同版本间行为不一致 (会被塞进 model_kwargs 当成请求体字段而非 HTTP 超时).

    :return: ChatOpenAI 客户端实例 (兼容 DeepSeek 等 OpenAI API 格式)
    :rtype: Any
    """
    return _get_llm()
