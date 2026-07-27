#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_customer_service_nodes.py
# @Author: 金松
# @Date: 2026/7/27
# @Desc: generate_node 单测 — 仅验证 prompt 构造正确性 (LLM 真实输出行为由 E2E 覆盖)

from typing import Any, Dict, List

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agents.customer_service.nodes import generate_node
from app.agents.customer_service.prompts import SYSTEM_PROMPT_BASE


class _FakeLLM:
    """记录传入 messages 并返回固定 AIMessage 的 LLM 替身。

    用于断言 generate_node 构造出的 prompt 与消息序列, 不真实调用 LLM。
    """

    def __init__(self) -> None:
        self.captured: List[Any] = []

    async def ainvoke(self, messages: List[Any]) -> AIMessage:
        """
        捕获 messages 并返回固定回复
        :param messages: generate_node 拼接出的完整消息序列
        :type messages: List[Any]
        :return: 固定 AIMessage (内容不影响断言)
        :rtype: AIMessage
        """
        self.captured = list(messages)
        return AIMessage(content="fake-reply")


def _build_state(messages: List[Any], context: List[Dict[str, str]]) -> Dict[str, Any]:
    """
    构造 generate_node 的 state
    :param messages: 消息序列 (历史 + 当前问题)
    :type messages: List[Any]
    :param context: 检索上下文 (命中时非空)
    :type context: List[Dict[str, str]]
    :return: 含 messages 与 retrieved_context 的 state 字典
    :rtype: Dict[str, Any]
    """
    return {"messages": messages, "retrieved_context": context}


async def test_hit_appends_kb_section(monkeypatch: pytest.MonkeyPatch) -> None:
    """(a) 命中时拼出的 prompt 含知识库段与人设基础。"""
    fake = _FakeLLM()
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: fake)
    context = [{"question": "红冲是什么", "answer": "红冲指冲销原蓝字发票"}]
    await generate_node(_build_state([HumanMessage(content="红冲是什么意思")], context))

    prompt = fake.captured[0].content
    assert "【知识库】" in prompt
    assert "红冲指冲销原蓝字发票" in prompt
    assert SYSTEM_PROMPT_BASE in prompt


async def test_miss_no_kb_no_force_human(monkeypatch: pytest.MonkeyPatch) -> None:
    """(b) 未命中: 不含知识库段, 且 prompt 恰为 SYSTEM_PROMPT_BASE (移除了强制转人工硬分支)。"""
    fake = _FakeLLM()
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: fake)
    await generate_node(_build_state([HumanMessage(content="我刚才问了什么")], []))

    prompt = fake.captured[0].content
    assert "【知识库】" not in prompt
    # 老 else 硬指令的特征短语已被移除
    assert "知识库未命中该问题" not in prompt
    assert "请告知用户暂未收录" not in prompt
    # 未命中时 prompt 恰等于静态人设基础 (证明 else 硬分支已移除)
    assert prompt == SYSTEM_PROMPT_BASE


async def test_prompt_contains_history_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    """(c) prompt 含「对话上下文支持」补丁段三类放行。"""
    fake = _FakeLLM()
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: fake)
    await generate_node(_build_state([HumanMessage(content="你是谁")], []))

    prompt = fake.captured[0].content
    assert "对话上下文支持" in prompt
    assert "回忆上文" in prompt
    assert "指代与追问" in prompt
    assert "身份与能力" in prompt


async def test_prompt_contains_md_cleanup_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """(d) prompt 含 Markdown→纯文本清洗指令。"""
    fake = _FakeLLM()
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: fake)
    await generate_node(_build_state([HumanMessage(content="退货政策")], []))

    prompt = fake.captured[0].content
    assert "格式清洗" in prompt
    assert "Markdown" in prompt


async def test_history_sequence_fully_injected(monkeypatch: pytest.MonkeyPatch) -> None:
    """(e) 历史消息序列完整注入: system prompt 首位 + 历史 Human/AI 对 + 当前问题。"""
    fake = _FakeLLM()
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: fake)
    history = [
        HumanMessage(content="历史问题1"),
        AIMessage(content="历史回答1"),
    ]
    current = HumanMessage(content="当前问题")
    await generate_node(_build_state(history + [current], []))

    # 首位为 system prompt (HumanMessage 承载), 内容恰为静态人设基础
    assert fake.captured[0].content == SYSTEM_PROMPT_BASE
    # 随后依次为历史 Human/AI 对 + 当前问题
    assert fake.captured[1].content == "历史问题1"
    assert fake.captured[2].content == "历史回答1"
    assert fake.captured[3].content == "当前问题"
    assert len(fake.captured) == 4
