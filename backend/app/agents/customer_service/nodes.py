#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: nodes.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 客服 Agent 节点函数

from typing import Any, Dict

from langchain_core.messages import HumanMessage

from app.agents.customer_service.prompts import SYSTEM_PROMPT_BASE
from app.agents.llm import get_llm
from app.core.database import AsyncSessionLocal
from app.services.retrieval_service import hybrid_search
from utils.logger_setup import logger


async def entry_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    入口节点: 记录会话信息
    :param state: 当前状态
    :type state: Dict[str, Any]
    :return: 状态更新 (空, 由下游节点处理)
    :rtype: Dict[str, Any]
    """
    logger.info(
        "Agent entry: session_id=%s, agent_id=%s, user_id=%d",
        state.get("session_id"),
        state.get("agent_id"),
        state.get("user_id", 0),
    )
    return {}


async def retrieve_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    检索节点: 从用户最新问题中检索知识库, 召回 top3 上下文
    :param state: 当前状态 (含 messages)
    :type state: Dict[str, Any]
    :return: 包含检索上下文的状态更新
    :rtype: Dict[str, Any]
    """
    messages = state.get("messages", [])
    if not messages:
        logger.warning("retrieve_node: 消息列表为空, 跳过检索")
        return {"retrieved_context": []}

    last_message = messages[-1]
    query = last_message.content if hasattr(last_message, "content") else str(last_message)

    try:
        async with AsyncSessionLocal() as db:
            context = await hybrid_search(db, query)
    except Exception:
        logger.exception("检索失败, 降级空 context")
        context = []

    return {"retrieved_context": context}


async def generate_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LLM 生成节点: 以 SYSTEM_PROMPT_BASE 为静态人设基础, 命中时动态拼接知识库段,
    结合历史消息序列调用 LLM 生成回复
    :param state: 当前状态 (含历史 messages 和检索上下文)
    :type state: Dict[str, Any]
    :return: 包含 AI 回复消息的状态更新
    :rtype: Dict[str, Any]
    """
    llm = get_llm()
    messages = list(state.get("messages", []))
    context = state.get("retrieved_context", [])

    # 三段分离: 静态人设基础 SYSTEM_PROMPT_BASE + (命中时)动态拼接的知识库段;
    # 未命中不再强制转人工, 由 LLM 依据 SYSTEM_PROMPT_BASE 的补丁段规则自行判定
    if context:
        kb_sections = "\n".join(f"{i + 1}. Q: {item['question']} A: {item['answer']}" for i, item in enumerate(context))
        system_prompt = f"{SYSTEM_PROMPT_BASE}\n【知识库】\n{kb_sections}"
    else:
        system_prompt = SYSTEM_PROMPT_BASE

    # 部分 API 网关不支持 system role, 用 HumanMessage 承载系统指令并置于序列首位
    messages = [HumanMessage(content=system_prompt)] + messages

    logger.debug(f"LLM call: messages count={len(messages)}, context_hit={bool(context)}")

    response = await llm.ainvoke(messages)

    return {"messages": [response]}
