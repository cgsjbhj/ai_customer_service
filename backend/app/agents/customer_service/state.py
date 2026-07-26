#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: state.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 客服 Agent 状态定义

from typing import Annotated, Dict, List, Sequence, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class CustomerServiceState(TypedDict):
    """
    客服 Agent 状态
    :ivar messages: LangChain 消息列表 (带 add_messages 归约器)
    :ivar session_id: 会话标识 (前端 UUID v4)
    :ivar agent_id: Agent 标识
    :ivar user_id: 用户 ID
    """

    messages: Annotated[Sequence[BaseMessage], add_messages]
    session_id: str
    agent_id: str
    user_id: int
    retrieved_context: List[Dict[str, str]]
