#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_message_filters.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 通知/广告标识消息过滤器单测（分析报告与群日摘要共用）

from app.services.message_filters import drop_notice_messages, is_notice_message


def test_is_notice_message() -> None:
    """字面包含【麦擎咨询】命中；空/None/无括号提及不命中。"""
    assert is_notice_message("【麦擎咨询】广告") is True
    assert is_notice_message("前缀【麦擎咨询】后缀") is True
    assert is_notice_message("【麦擎咨询】\n换行") is True
    assert is_notice_message("") is False
    assert is_notice_message(None) is False
    assert is_notice_message("提到麦擎咨询但无括号") is False
    assert is_notice_message("【 麦擎咨询 】带空格") is False  # 字面匹配，括号内带空格不命中


def test_drop_notice_messages() -> None:
    """命中标识整条丢弃，其余保留原顺序。"""
    messages = [
        {"msgid": "1", "content": "【麦擎咨询】广告"},
        {"msgid": "2", "content": "正常咨询"},
        {"msgid": "3", "content": None},
        {"msgid": "4", "content": "【麦擎咨询】再一条广告"},
    ]
    out = drop_notice_messages(messages)
    assert [m["msgid"] for m in out] == ["2", "3"]
