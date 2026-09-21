#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: mention_parser.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: 群聊消息 @机器人名 前缀的识别、判定与剥离 (纯字符串变换, 无 DB/外部依赖)


class MentionParser:
    """群聊消息中 @机器人名 前缀的判定与剥离工具。"""

    @staticmethod
    def has_mention(content: str, robot_name: str, is_group_chat: bool) -> bool:
        """
        判定消息内容是否以 @机器人名 开头

        与 parse 的前缀匹配规则完全一致 (同一前缀构造、同样兼容带空格与不带空格、同样仅认消息开头),
        是触发门禁与剥离共用的单一事实来源。非群聊、内容为空、机器人名缺失或纯空白时恒为 False。

        :param content: 原始消息内容
        :type content: str
        :param robot_name: 机器人名 (首尾空格会被忽略)
        :type robot_name: str
        :param is_group_chat: 是否群聊消息
        :type is_group_chat: bool
        :return: 内容以 @机器人名 开头时为 True, 否则为 False
        :rtype: bool
        """
        if not is_group_chat or not content or not robot_name or not robot_name.strip():
            return False
        return content.startswith(f"@{robot_name.strip()}")

    @staticmethod
    def parse(content: str, robot_name: str, is_group_chat: bool) -> str:
        """
        剥离群聊消息开头的 @机器人名 前缀

        仅当 has_mention 判定命中时剥离 (群聊、内容非空、配置了机器人名且以 @机器人名 开头);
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
        if not MentionParser.has_mention(content, robot_name, is_group_chat):
            return content
        return content[len(f"@{robot_name.strip()}") :].lstrip()
