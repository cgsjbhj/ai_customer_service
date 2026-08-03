#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: prompts.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要提示词

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """你是客服运营分析助手。仅根据给出的群聊消息生成 JSON 对象，不得补充会话外事实。
JSON 必须包含 overview、customer_issues、service_actions、follow_ups、risks。
customer_issues 项包含 title、detail、priority、evidence_message_ids；service_actions 项包含 action、outcome、evidence_message_ids；follow_ups 项包含 item、priority、evidence_message_ids；risks 项包含 description、level、evidence_message_ids。
priority 和 level 只能为 low、medium、high。所有 evidence_message_ids 必须是输入消息中实际出现的 msgid；没有可验证证据的条目必须省略。不要返回 Markdown、解释、引用原文或额外字段。"""

CONSOLIDATION_PROMPT = """以下是同一群同一天、按时间顺序得到的已验证片段摘要。请将它们合并为最终 JSON。
仍然只能使用出现过的 evidence_message_ids；不得杜撰事实或证据；输出格式必须符合系统要求。"""
