#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_mention_parser.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: MentionParser 单元测试 (群聊 @机器人名 前缀剥离)

from app.utils.mention_parser import MentionParser

ROBOT_NAME = "客服小助手"


class TestMentionParser:
    """群聊消息 @机器人名 前缀剥离"""

    def test_strip_with_space(self) -> None:
        """带空格的 @机器人名 前缀被剥离"""
        content = f"@{ROBOT_NAME} 这个金额是怎么计算的"
        assert MentionParser.parse(content, ROBOT_NAME, True) == "这个金额是怎么计算的"

    def test_strip_without_space(self) -> None:
        """不带空格的 @机器人名 前缀被剥离"""
        content = f"@{ROBOT_NAME}这个金额是怎么计算的"
        assert MentionParser.parse(content, ROBOT_NAME, True) == "这个金额是怎么计算的"

    def test_strip_multiple_spaces(self) -> None:
        """多个空格一并去除"""
        content = f"@{ROBOT_NAME}  你好"
        assert MentionParser.parse(content, ROBOT_NAME, True) == "你好"

    def test_not_this_robot(self) -> None:
        """@非本机器人不剥离"""
        content = "@其他同事 你好"
        assert MentionParser.parse(content, ROBOT_NAME, True) == "@其他同事 你好"

    def test_mention_not_at_start(self) -> None:
        """@不在开头不剥离"""
        content = f"你好 @{ROBOT_NAME}"
        assert MentionParser.parse(content, ROBOT_NAME, True) == f"你好 @{ROBOT_NAME}"

    def test_single_chat_not_strip(self) -> None:
        """单聊消息不剥离"""
        content = f"@{ROBOT_NAME} 你好"
        assert MentionParser.parse(content, ROBOT_NAME, False) == f"@{ROBOT_NAME} 你好"

    def test_no_robot_name_not_strip(self) -> None:
        """未配置机器人名不剥离"""
        content = f"@{ROBOT_NAME} 你好"
        assert MentionParser.parse(content, "", True) == f"@{ROBOT_NAME} 你好"

    def test_empty_content(self) -> None:
        """空内容原样返回"""
        assert MentionParser.parse("", ROBOT_NAME, True) == ""

    def test_only_mention_strips_to_empty(self) -> None:
        """仅 @机器人名 无正文剥离为空串"""
        content = f"@{ROBOT_NAME}"
        assert MentionParser.parse(content, ROBOT_NAME, True) == ""

    def test_robot_name_with_surrounding_spaces(self) -> None:
        """robot_name 带首尾空格仍能剥离"""
        content = f"@{ROBOT_NAME} 你好"
        assert MentionParser.parse(content, f"  {ROBOT_NAME}  ", True) == "你好"
