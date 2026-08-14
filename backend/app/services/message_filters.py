#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: message_filters.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 聊天消息通用过滤器 — 通知/广告标识消息丢弃（聊天分析报告与群日摘要共用）

from typing import Any, Dict, List

# 麦擎咨询通知/广告标识：字面包含即整条丢弃
MAIQING_NOTICE_MARKER = "【麦擎咨询】"


def is_notice_message(content: Any) -> bool:
    """
    检测消息是否含【麦擎咨询】通知/广告标识（字面包含）。

    :param content: 消息文本
    :type content: Any
    :return: 命中标识返回 True
    :rtype: bool
    """
    if not content:
        return False
    return MAIQING_NOTICE_MARKER in str(content)


def drop_notice_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    丢弃含【麦擎咨询】通知标识的消息（不进入任何后续分析/LLM）。

    :param messages: 消息列表
    :type messages: List[Dict[str, Any]]
    :return: 过滤后的消息列表
    :rtype: List[Dict[str, Any]]
    """
    return [m for m in messages if not is_notice_message(m.get("content"))]
