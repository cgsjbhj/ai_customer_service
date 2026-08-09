#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: consumer/redis_streams_adapter.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 使用单一 FastStream RedisBroker 注册并运行 Redis Streams 消费者

import hashlib
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, Set

from faststream.exceptions import RejectMessage
from faststream.message import StreamMessage
from faststream.middlewares.acknowledgement.config import AckPolicy
from faststream.redis import RedisBroker, StreamSub

from app.core.config import settings
from consumer.base_consumer import BaseConsumer, ConsumerResult
from consumer.broker_adapter import BrokerAdapter
from consumer.queue_names import (
    AGENT_TASK_QUEUE,
    CONVERSATION_PERSIST_QUEUE,
    KNOWLEDGE_IMPORT_QUEUE,
    WEBHOOK_AGENT_TASK_QUEUE,
)
from utils.constants import (
    CONSUMER_GROUP,
    KNOWLEDGE_IMPORT_GROUP,
    KNOWLEDGE_IMPORT_STREAM,
    PERSIST_GROUP,
    PERSIST_STREAM,
    TASK_STREAM,
    WEBHOOK_GROUP,
    WEBHOOK_TASK_STREAM,
)
from utils.logger_setup import logger

REDIS_STREAM_POLLING_INTERVAL_MS: int = 5000
MESSAGE_DIGEST_LENGTH: int = 12


@dataclass(frozen=True)
class RedisStreamTopology:
    """描述一个逻辑队列对应的 Redis Stream 消费拓扑。"""

    stream_name: str
    group_name: str
    consumer_name: str
    polling_interval: int
    min_idle_time: Optional[int] = None

    def create_subscription(self) -> StreamSub:
        """
        创建 FastStream Redis Stream 订阅配置
        :return: Redis Stream 订阅配置
        :rtype: StreamSub
        """
        return StreamSub(
            self.stream_name,
            group=self.group_name,
            consumer=self.consumer_name,
            polling_interval=self.polling_interval,
            min_idle_time=self.min_idle_time,
        )


def build_redis_stream_topologies(
    process_id: Optional[int] = None,
) -> Dict[str, RedisStreamTopology]:
    """
    构建四个逻辑队列到现有 Redis Streams 拓扑的映射
    :param process_id: 用于生成进程唯一消费者名称的进程 ID，默认使用当前进程
    :type process_id: Optional[int]
    :return: 以逻辑队列名索引的 Redis Streams 拓扑
    :rtype: Dict[str, RedisStreamTopology]
    """
    resolved_process_id = os.getpid() if process_id is None else process_id
    return {
        AGENT_TASK_QUEUE: RedisStreamTopology(
            stream_name=TASK_STREAM,
            group_name=CONSUMER_GROUP,
            consumer_name=f"gm-worker-{resolved_process_id}",
            polling_interval=REDIS_STREAM_POLLING_INTERVAL_MS,
        ),
        CONVERSATION_PERSIST_QUEUE: RedisStreamTopology(
            stream_name=PERSIST_STREAM,
            group_name=PERSIST_GROUP,
            consumer_name=f"gm-persist-worker-{resolved_process_id}",
            polling_interval=REDIS_STREAM_POLLING_INTERVAL_MS,
        ),
        KNOWLEDGE_IMPORT_QUEUE: RedisStreamTopology(
            stream_name=KNOWLEDGE_IMPORT_STREAM,
            group_name=KNOWLEDGE_IMPORT_GROUP,
            consumer_name=f"gm-knowledge-worker-{resolved_process_id}",
            polling_interval=REDIS_STREAM_POLLING_INTERVAL_MS,
        ),
        WEBHOOK_AGENT_TASK_QUEUE: RedisStreamTopology(
            stream_name=WEBHOOK_TASK_STREAM,
            group_name=WEBHOOK_GROUP,
            consumer_name=f"gm-webhook-worker-{resolved_process_id}",
            polling_interval=REDIS_STREAM_POLLING_INTERVAL_MS,
        ),
    }


async def decode_raw_message(message: StreamMessage[Any]) -> bytes:
    """
    从 FastStream 通用消息中提取未经业务解包的原始字节
    :param message: FastStream 已解析但尚未解码的通用消息
    :type message: StreamMessage[Any]
    :return: 原始消息字节
    :rtype: bytes
    :raises TypeError: 当 Broker 提供的消息体不是字节时
    """
    if not isinstance(message.body, bytes):
        raise TypeError("Redis Streams 原始消息体必须是 bytes")
    return message.body


def build_message_digest(raw_message: bytes) -> str:
    """
    生成不暴露原始载荷的受限消息摘要
    :param raw_message: 原始消息字节
    :type raw_message: bytes
    :return: 截断后的 SHA-256 十六进制摘要
    :rtype: str
    """
    return hashlib.sha256(raw_message).hexdigest()[:MESSAGE_DIGEST_LENGTH]


class RedisStreamsAdapter(BrokerAdapter):
    """使用一个 FastStream RedisBroker 承载全部 Redis Streams 订阅。"""

    def __init__(
        self,
        redis_url: str = "",
        broker: Optional[RedisBroker] = None,
        topologies: Optional[Dict[str, RedisStreamTopology]] = None,
    ) -> None:
        """
        初始化 Redis Streams Broker 适配器
        :param redis_url: FastStream Redis 连接地址
        :type redis_url: str
        :param broker: 可注入的进程级 FastStream RedisBroker
        :type broker: Optional[RedisBroker]
        :param topologies: 可注入的逻辑队列拓扑映射
        :type topologies: Optional[Dict[str, RedisStreamTopology]]
        :return: None
        :rtype: None
        """
        resolved_url = redis_url or settings.FASTSTREAM_REDIS_URL
        self._broker = RedisBroker(resolved_url) if broker is None else broker
        self._topologies = build_redis_stream_topologies() if topologies is None else topologies
        self._registered_queue_names: Set[str] = set()

    @property
    def broker(self) -> RedisBroker:
        """
        获取当前进程唯一的 FastStream RedisBroker
        :return: FastStream RedisBroker 实例
        :rtype: RedisBroker
        """
        return self._broker

    def register_consumer(self, consumer: BaseConsumer) -> None:
        """
        把业务消费者映射为 FastStream Redis Stream 订阅
        :param consumer: 中间件无关的业务消费者实例
        :type consumer: BaseConsumer
        :return: None
        :rtype: None
        :raises ValueError: 当逻辑队列没有 Redis 拓扑或已被注册时
        """
        topology = self._topologies.get(consumer.queue_name)
        if topology is None:
            raise ValueError(f"未配置 Redis Streams 拓扑: queue_name={consumer.queue_name}")
        if consumer.queue_name in self._registered_queue_names:
            raise ValueError(f"Redis Streams 逻辑队列已注册: queue_name={consumer.queue_name}")

        subscriber = self._broker.subscriber(
            stream=topology.create_subscription(),
            decoder=decode_raw_message,
            ack_policy=AckPolicy.REJECT_ON_ERROR,
            max_workers=consumer.max_workers,
        )
        subscriber(self._build_handler(consumer))
        self._registered_queue_names.add(consumer.queue_name)

    def _build_handler(self, consumer: BaseConsumer) -> Callable[[bytes], Awaitable[None]]:
        """
        构建将通用消费结果映射为 Redis XACK 或保留 PEL 的订阅处理函数
        :param consumer: 中间件无关的业务消费者实例
        :type consumer: BaseConsumer
        :return: FastStream Redis subscriber 处理函数
        :rtype: Callable[[bytes], Awaitable[None]]
        """

        async def handle_message(raw_message: bytes) -> None:
            """
            消费原始消息并应用 Redis Streams 确认语义
            :param raw_message: Redis Stream 原始消息字节
            :type raw_message: bytes
            :return: None
            :rtype: None
            :raises RejectMessage: 当消息需要保留在 Pending Entries List 时
            """
            result = await consumer.consume(raw_message)
            if result is ConsumerResult.RETRY:
                raise RejectMessage()
            if result is ConsumerResult.DROP:
                logger.bind(
                    queue_name=consumer.queue_name,
                    raw_message_size=len(raw_message),
                    message_digest=build_message_digest(raw_message),
                ).warning("永久失败消息已丢弃并确认")

        return handle_message

    async def start(self) -> None:
        """
        启动唯一 RedisBroker 及全部已注册订阅
        :return: None
        :rtype: None
        """
        await self._broker.start()

    async def stop(self) -> None:
        """
        停止唯一 RedisBroker 及全部已注册订阅
        :return: None
        :rtype: None
        """
        await self._broker.stop()
