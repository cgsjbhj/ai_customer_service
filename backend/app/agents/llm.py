#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: llm.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: LLM 客户端封装骨架 (基于 settings 的 LLM_* 配置, 懒加载具体 provider)

from typing import Any

from langchain_openai import ChatOpenAI

from app.core.config import settings
from utils.logger_setup import logger


def get_llm() -> Any:
    """
    构造 LLM 客户端
    :return: ChatOpenAI 客户端实例 (兼容 DeepSeek 等 OpenAI API 格式)
    :rtype: Any
    """
    logger.info(
        "初始化 LLM 客户端: model={}, base_url={}",
        settings.LLM_MODEL,
        settings.LLM_BASE_URL,
    )
    return ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        request_timeout=settings.LLM_REQUEST_TIMEOUT,
        max_tokens=settings.LLM_MAX_TOKENS,
    )
