#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: mention_parser.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: 群聊消息 @机器人名 前缀识别与剥离 (纯字符串变换, 无 DB/外部依赖)


class MentionParser:
    """群聊消息中 @机器人名 前缀的识别与剥离工具。"""

    @staticmethod
    def parse(content: str, robot_name: str, is_group_chat: bool) -> str:
        """
        剥离群聊消息开头的 @机器人名 前缀

        仅当群聊、内容非空、配置了机器人名且内容以 @机器人名 开头时生效;
        兼容「@名 内容」带空格与「@名内容」不带空格两种格式, 剥离后移除前导空白。

        :param content: 原始消息内容
        :type content: str
        :param robot_name: 机器人名 (首尾空格会被忽略)
        :type robot_name: str
        :param is_group_chat: 是否群聊消息
        :type is_group_chat: bool
        :return: 剥离 @机器人名 前缀后的内容; 不满足剥离条件时返回原内容
        :rtype: str
        """
        if not is_group_chat or not content or not robot_name:
            return content
        prefix = f"@{robot_name.strip()}"
        if not content.startswith(prefix):
            return content
        return content[len(prefix) :].lstrip()
