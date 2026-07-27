#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: consumer/base_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 构建一个基础消费者类

import asyncio
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, ClassVar

from utils.logger_setup import logger


class ConsumerResult(Enum):
    """定义与消息中间件无关的消费结果。"""

    SUCCESS = "success"
    RETRY = "retry"
    DROP = "drop"


class ConsumerError(Exception):
    """消费处理异常基类。"""


class PermanentConsumerError(ConsumerError):
    """表示重试无法恢复、应终止处理当前消息的异常。"""


class TransientConsumerError(ConsumerError):
    """表示可能通过重试恢复、不应确认当前消息的异常。"""


class BaseConsumer(ABC):
    """定义中间件无关的业务消费者模板。"""

    queue_name: ClassVar[str]
    max_workers: ClassVar[int]

    def __init__(self) -> None:
        """
        初始化消费者并校验通用消费配置
        :return: None
        :rtype: None
        """
        self._validate_configuration()

    @classmethod
    def _validate_configuration(cls) -> None:
        """
        校验子类声明的逻辑队列名和最大并发数
        :return: None
        :rtype: None
        :raises TypeError: 当配置类型不正确时
        :raises ValueError: 当配置值无效时
        """
        queue_name = getattr(cls, "queue_name", None)
        if not isinstance(queue_name, str):
            raise TypeError("queue_name 必须是字符串")
        if not queue_name.strip():
            raise ValueError("queue_name 不能为空")

        max_workers = getattr(cls, "max_workers", None)
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers 必须是整数")
        if max_workers <= 0:
            raise ValueError("max_workers 必须大于 0")

    def unpack_message(self, raw_message: bytes) -> Any:
        """
        将中间件提供的原始字节解包为业务载荷，默认保持原始字节
        :param raw_message: 原始消息字节
        :type raw_message: bytes
        :return: 解包后的业务载荷
        :rtype: Any
        """
        return raw_message

    @abstractmethod
    async def process_message(self, payload: Any) -> None:
        """
        处理解包后的业务载荷
        :param payload: 解包后的业务载荷
        :type payload: Any
        :return: None
        :rtype: None
        """

    async def consume(self, raw_message: bytes) -> ConsumerResult:
        """
        统一编排消息解包、业务处理和异常分类
        :param raw_message: 原始消息字节
        :type raw_message: bytes
        :return: 供 Broker 适配器转换确认动作的消费结果
        :rtype: ConsumerResult
        :raises asyncio.CancelledError: 当消费任务被取消时继续传播取消信号
        """
        try:
            payload = self.unpack_message(raw_message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.bind(
                queue_name=self.queue_name,
                failure_stage="unpack",
                exception_type=exc.__class__.__name__,
                raw_message_size=len(raw_message),
            ).opt(exception=True).warning("消费者消息解包失败")
            return ConsumerResult.DROP

        try:
            await self.process_message(payload)
        except asyncio.CancelledError:
            raise
        except PermanentConsumerError as exc:
            logger.bind(
                queue_name=self.queue_name,
                failure_stage="process",
                exception_type=exc.__class__.__name__,
            ).opt(exception=True).warning("消费者发生永久业务失败")
            return ConsumerResult.DROP
        except TransientConsumerError as exc:
            logger.bind(
                queue_name=self.queue_name,
                failure_stage="process",
                exception_type=exc.__class__.__name__,
            ).opt(exception=True).warning("消费者发生瞬时业务失败")
            return ConsumerResult.RETRY
        except Exception as exc:
            logger.bind(
                queue_name=self.queue_name,
                failure_stage="process",
                exception_type=exc.__class__.__name__,
            ).opt(exception=True).error("消费者发生未分类异常")
            return ConsumerResult.RETRY

        return ConsumerResult.SUCCESS
