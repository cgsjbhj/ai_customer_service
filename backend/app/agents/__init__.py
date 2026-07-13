#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: LangGraph Agent 编排层 + 全局 Agent 注册表
#       新增 Agent 只需在 AGENT_REGISTRY 中注册映射

from typing import Any, Callable

from app.agents.customer_service import build_graph as build_customer_service_graph

# Agent 注册表: agent_id -> build_graph() 工厂函数
# 后续新增 agent 只需在此添加映射
AGENT_REGISTRY: dict[str, Callable[[], Any]] = {
    "customer_service": build_customer_service_graph,
}

# Agent 元信息: agent_id -> {name, description, icon}
# 仅已注册的 agent 才会出现在 /agents/list 中
AGENT_META: dict[str, dict[str, str]] = {
    "customer_service": {
        "name": "智能客服",
        "description": "通用智能客服助手",
        "icon": "Robot",
    },
}


def get_agent_graph(agent_id: str) -> Any:
    """
    根据 agent_id 获取对应的编译后 StateGraph
    :param agent_id: Agent 标识
    :type agent_id: str
    :return: 编译后的可执行图
    :rtype: Any
    :raises ValueError: agent_id 未注册时抛出
    """
    builder = AGENT_REGISTRY.get(agent_id)
    if builder is None:
        raise ValueError(f"未知的 Agent: {agent_id!r}, 可用: {list(AGENT_REGISTRY)}")
    return builder()
