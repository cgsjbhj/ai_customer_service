#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: consumer/broker_adapter.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 定义中间件无关的消息消费者 Broker 适配器契约

from abc import ABC, abstractmethod

from consumer.base_consumer import BaseConsumer


class BrokerAdapter(ABC):
    """定义业务消费者注册和 Broker 生命周期的中间件无关边界。"""

    @abstractmethod
    def register_consumer(self, consumer: BaseConsumer) -> None:
        """
        注册业务消费者
        :param consumer: 中间件无关的业务消费者实例
        :type consumer: BaseConsumer
        :return: None
        :rtype: None
        """

    @abstractmethod
    async def start(self) -> None:
        """
        启动 Broker 连接和已注册订阅
        :return: None
        :rtype: None
        """

    @abstractmethod
    async def stop(self) -> None:
        """
        停止 Broker 连接和已注册订阅
        :return: None
        :rtype: None
        """
