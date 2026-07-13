#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: nodes.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 客服 Agent 节点函数

from typing import Any, Dict

from langchain_core.messages import HumanMessage

from app.agents.llm import get_llm
from utils.logger_setup import logger

# 系统提示词 (作为首条用户消息注入, 适配不支持 system role 的 API)
SYSTEM_PROMPT = (
    "【系统指令】你是一个专业的智能客服助手，名为「智能客服」。\n\n"
    "你的职责是：\n"
    "1. 友好、耐心地回答用户的问题\n"
    "2. 语气专业且亲切，使用中文回复\n"
    "3. 如果用户的问题超出你的知识范围，请如实告知\n"
    "4. 保持回答简洁清晰\n\n"
    "请开始对话。"
)


async def entry_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    入口节点: 记录会话信息, 确保 system prompt 存在
    :param state: 当前状态
    :type state: Dict[str, Any]
    :return: 状态更新 (空, system prompt 由 llm_call 动态注入)
    :rtype: Dict[str, Any]
    """
    logger.info(
        "Agent entry: session_id=%s, agent_id=%s, user_id=%d",
        state.get("session_id"),
        state.get("agent_id"),
        state.get("user_id", 0),
    )
    # 无需修改 state, 交给 llm_call_node 处理
    return {}


async def llm_call_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LLM 调用节点: 注入 system prompt 并调用 LLM 生成回复
    :param state: 当前状态 (含历史 messages)
    :type state: Dict[str, Any]
    :return: 包含 AI 回复消息的状态更新
    :rtype: Dict[str, Any]
    """
    llm = get_llm()

    # 从 state 中提取历史消息
    messages = list(state.get("messages", []))

    # 部分 API 网关不支持 system role, 用 HumanMessage 承载系统指令
    has_system = any(
        getattr(m, "type", None) == "system"
        or (isinstance(m, HumanMessage) and m.content.startswith("【系统指令】"))
        for m in messages
    )
    if not has_system:
        messages = [HumanMessage(content=SYSTEM_PROMPT)] + messages

    logger.debug("LLM call: messages count=%d", len(messages))

    # 调用 LLM
    response = await llm.ainvoke(messages)

    return {"messages": [response]}
