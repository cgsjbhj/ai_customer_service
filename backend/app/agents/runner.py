#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: runner.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 可复用的 Agent 调用入口 (供 endpoint 与消费者共用, 避免消费者依赖 endpoint 模块)

from typing import Any, Dict, List

from langchain_core.messages import AIMessage, HumanMessage

from app.agents import get_agent_graph
from utils.logger_setup import logger


async def call_agent(
    agent_id: str,
    session_id: str,
    user_id: int,
    history: List[Dict[str, Any]],
    question: str,
) -> str:
    """
    调用 Agent 生成回复: 用已补全的历史问答构建上下文, 追加当前提问后驱动 graph

    :param agent_id: Agent 标识
    :type agent_id: str
    :param session_id: 会话 ID
    :type session_id: str
    :param user_id: 用户 ID
    :type user_id: int
    :param history: 已补全的历史问答对 (每项含 question/answer)
    :type history: List[Dict[str, Any]]
    :param question: 当前用户提问
    :type question: str
    :return: Agent 生成的回复内容
    :rtype: str
    """
    try:
        lc_messages: List[Any] = []
        for pair in history:
            if pair.get("question"):
                lc_messages.append(HumanMessage(content=pair["question"]))
            if pair.get("answer"):
                lc_messages.append(AIMessage(content=pair["answer"]))
        # 当前提问作为最后一条用户消息, 否则 graph 无法回答本次问题
        lc_messages.append(HumanMessage(content=question))

        graph = get_agent_graph(agent_id)
        result = await graph.ainvoke(
            {
                "messages": lc_messages,
                "session_id": session_id,
                "agent_id": agent_id,
                "user_id": user_id,
            }
        )
        logger.info(f"Agent 调用成功: session_id={session_id}, agent_id={agent_id}, result={result}")
        final_messages = result.get("messages", [])
        if final_messages:
            last = final_messages[-1]
            if hasattr(last, "content"):
                return last.content

        return "抱歉，我暂时无法回复这个问题。"

    except ValueError as exc:
        logger.error("Agent 调用失败: {}", exc, exc_info=True)
        return f"系统错误: {exc}"
    except Exception as exc:
        logger.error("Agent 调用异常: {}", exc, exc_info=True)
        return "系统繁忙，请稍后再试。"
