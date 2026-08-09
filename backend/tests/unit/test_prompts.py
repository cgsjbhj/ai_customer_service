#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_prompts.py
# @Author: 金松
# @Date: 2026/7/28
# @Desc: SYSTEM_PROMPT_BASE 常量断言单测 — 契约守卫,防止格式清洗作用域回退

from app.agents.customer_service.prompts import SYSTEM_PROMPT_BASE


class TestSystemPromptBase:
    """SYSTEM_PROMPT_BASE 常量断言。"""

    def test_format_cleaning_scope_covers_all_output(self) -> None:
        """
        断言格式清洗作用域已扩展为"全部回复输出"。
        :return: None
        :rtype: None
        """
        assert "全部回复输出严禁任何 Markdown 符号" in SYSTEM_PROMPT_BASE, "格式清洗作用域应覆盖全部输出(含 LLM 自生成)"

    def test_forbidden_markdown_symbols_are_enumerated(self) -> None:
        """
        断言 5 类禁止 Markdown 符号在规则文本中被显式枚举。
        :return: None
        :rtype: None
        """
        phrases = [
            "**加粗**",
            "*斜体*",
            "# 标题",
            "`代码`",
            "- 列表",
        ]
        for phrase in phrases:
            assert phrase in SYSTEM_PROMPT_BASE, f"格式清洗段缺失禁止符号描述: {phrase!r}"

    def test_plain_text_emphasis_alternative_provided(self) -> None:
        """
        断言格式清洗规则给出了纯文字强调替代方案。
        :return: None
        :rtype: None
        """
        assert "纯文字" in SYSTEM_PROMPT_BASE, "应提供纯文字替代方案(如'重点注意:')"
