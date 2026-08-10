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
    获取 LLM 客户端实例 (从 app.core.llm_client 单例获取)

    :return: ChatOpenAI 客户端实例 (兼容 DeepSeek 等 OpenAI API 格式)
    :rtype: Any
    """
    return _get_llm()
