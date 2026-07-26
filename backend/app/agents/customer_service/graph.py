#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: graph.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 客服 Agent 的 StateGraph 组装

from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.customer_service.nodes import entry_node, generate_node, retrieve_node
from app.agents.customer_service.state import CustomerServiceState


def build_graph() -> Any:
    """
    组装并编译客服 Agent 的 StateGraph
    :return: 编译后的可执行图 (Runnable)
    :rtype: Any
    """
    workflow = StateGraph(CustomerServiceState)

    # 注册节点
    workflow.add_node("entry", entry_node)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("generate", generate_node)

    # 连线: START -> entry -> retrieve -> generate -> END
    workflow.add_edge(START, "entry")
    workflow.add_edge("entry", "retrieve")
    workflow.add_edge("retrieve", "generate")
    workflow.add_edge("generate", END)

    return workflow.compile()
