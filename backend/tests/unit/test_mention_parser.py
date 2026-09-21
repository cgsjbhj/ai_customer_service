#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_mention_parser.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: MentionParser 单元测试 (群聊 @机器人名 前缀判定与剥离)

import pytest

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


class TestMentionParserHasMention:
    """@机器人名 前缀判定 (门禁与剥离共用的单一事实来源)"""

    def test_mention_with_space(self) -> None:
        """@开头带空格判定为是"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME} 你好", ROBOT_NAME, True) is True

    def test_mention_without_space(self) -> None:
        """@开头不带空格判定为是"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME}你好", ROBOT_NAME, True) is True

    def test_only_mention(self) -> None:
        """仅 @机器人名 判定为是"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME}", ROBOT_NAME, True) is True

    def test_not_this_robot(self) -> None:
        """@非本机器人判定为否"""
        assert MentionParser.has_mention("@其他同事 你好", ROBOT_NAME, True) is False

    def test_mention_not_at_start(self) -> None:
        """@不在开头判定为否"""
        assert MentionParser.has_mention(f"你好 @{ROBOT_NAME}", ROBOT_NAME, True) is False

    def test_single_chat(self) -> None:
        """单聊消息判定为否"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME} 你好", ROBOT_NAME, False) is False

    def test_empty_robot_name(self) -> None:
        """未配置机器人名判定为否"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME} 你好", "", True) is False

    def test_whitespace_robot_name(self) -> None:
        """纯空白机器人名判定为否 (空名判断对齐前缀构造, 避免被误当作 @ 前缀)"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME} 你好", "   ", True) is False

    def test_empty_content(self) -> None:
        """空内容判定为否"""
        assert MentionParser.has_mention("", ROBOT_NAME, True) is False

    def test_robot_name_with_surrounding_spaces(self) -> None:
        """robot_name 带首尾空格仍判定为是"""
        assert MentionParser.has_mention(f"@{ROBOT_NAME} 你好", f"  {ROBOT_NAME}  ", True) is True


class TestParseHasMentionConsistency:
    """parse 与 has_mention 一致性 (parse 不剥 ⇔ has_mention 为 False, 锁定单一事实来源)"""

    @pytest.mark.parametrize(
        "content,robot_name,is_group_chat",
        [
            (f"@{ROBOT_NAME} 你好", ROBOT_NAME, True),
            (f"@{ROBOT_NAME}你好", ROBOT_NAME, True),
            (f"@{ROBOT_NAME}", ROBOT_NAME, True),
            (f"@{ROBOT_NAME}  你好", ROBOT_NAME, True),
            ("@其他同事 你好", ROBOT_NAME, True),
            (f"你好 @{ROBOT_NAME}", ROBOT_NAME, True),
            (f"@{ROBOT_NAME} 你好", ROBOT_NAME, False),
            (f"@{ROBOT_NAME} 你好", "", True),
            (f"@{ROBOT_NAME} 你好", "   ", True),
            ("", ROBOT_NAME, True),
        ],
    )
    def test_parse_and_has_mention_consistent(self, content: str, robot_name: str, is_group_chat: bool) -> None:
        """剥离是否生效与判定结果逐输入一致"""
        stripped = MentionParser.parse(content, robot_name, is_group_chat)
        assert (stripped != content) == MentionParser.has_mention(content, robot_name, is_group_chat)
