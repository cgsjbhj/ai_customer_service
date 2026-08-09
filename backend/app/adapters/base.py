#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: base.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: 外部系统适配器抽象基类
from abc import ABC, abstractmethod
from typing import Any, Dict, Union


class BaseAdapter(ABC):
    """外部系统适配器抽象基类，声明 login 和 send_message 接口。"""

    def __init__(self, robot_key: str, config: Dict[str, Any]) -> None:
        """
        初始化适配器
        :param robot_key: 外部系统标识
        :type robot_key: str
        :param config: 适配器配置 (access_key, access_secret, api_base_url 等)
        :type config: Dict[str, Any]
        :return: None
        :rtype: None
        """
        self.robot_key = robot_key
        self.config = config

    @abstractmethod
    async def login(self) -> Union[str, bool]:
        """
        登录并返回 accessToken
        :return: 认证 token
        :rtype: Union[str, bool]
        """

    @abstractmethod
    async def send_message(
        self,
        content: str,
        conversation_id: str,
        is_group_chat: bool,
        msg_type: str,
        pic: str = "",
    ) -> bool:
        """
        发送消息到外部系统
        :param content: 文本内容 (msg_type=text 时)
        :type content: str
        :param conversation_id: 外部会话 ID
        :type conversation_id: str
        :param is_group_chat: 是否群聊
        :type is_group_chat: bool
        :param msg_type: 消息类型 text / image
        :type msg_type: str
        :param pic: 图片 COS URL (msg_type=image 时)
        :type pic: str
        :return: 发送成功返回 True
        :rtype: bool
        """
