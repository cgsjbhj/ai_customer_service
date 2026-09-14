#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: producer.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 异步任务生产者适配器 - 抽象基类 + FastStream RedisStream 实现 + 工厂函数

import json
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from faststream.redis import RedisBroker
from pydantic import BaseModel

from app.core.config import settings
from utils.constants import STREAM_MAXLEN, TASK_STREAM
from utils.logger_setup import get_request_id, logger
from utils.serializers import serialize_task_message


class TaskPayload(BaseModel):
    """
    异步任务载荷: 与 TaskMessage 八字段对齐, 经 protobuf 序列化后发布到 Redis Stream

    :ivar session_id: 会话 ID
    :ivar agent_id: Agent 标识
    :ivar user_id: 用户 ID
    :ivar question_seq_id: 提问序号 (会话内自增)
    :ivar question: 用户提问内容
    :ivar question_at: 提问发送时间 (毫秒级时间戳)
    :ivar request_id: 请求 ID (贯穿生产者→消息→消费者日志)
    :ivar callback_url: webhook 回调 URL (外部系统异步取回答; 为空则消费者不回调)
    """

    session_id: str
    agent_id: str
    user_id: int
    question_seq_id: int
    question: str
    question_at: int
    request_id: str
    callback_url: str = ""

    @classmethod
    def build(
        cls,
        session_id: str,
        agent_id: str,
        user_id: int,
        question_seq_id: int,
        question: str,
        question_at: int,
        request_id: Optional[str] = None,
        callback_url: Optional[str] = None,
    ) -> "TaskPayload":
        """
        构建任务载荷, 未显式传入 request_id 时从当前上下文 ContextVar 自动注入

        :param session_id: 会话 ID
        :type session_id: str
        :param agent_id: Agent 标识
        :type agent_id: str
        :param user_id: 用户 ID
        :type user_id: int
        :param question_seq_id: 提问序号
        :type question_seq_id: int
        :param question: 用户提问内容
        :type question: str
        :param question_at: 提问发送时间 (毫秒级时间戳)
        :type question_at: int
        :param request_id: 请求 ID, 为 None 时取 logger_setup.get_request_id()
        :type request_id: Optional[str]
        :param callback_url: webhook 回调 URL, 为 None 时置空字符串 (消费者不回调)
        :type callback_url: Optional[str]
        :return: 填充好的 TaskPayload 实例
        :rtype: TaskPayload
        """
        return cls(
            session_id=session_id,
            agent_id=agent_id,
            user_id=user_id,
            question_seq_id=question_seq_id,
            question=question,
            question_at=question_at,
            request_id=request_id if request_id is not None else get_request_id(),
            callback_url=callback_url or "",
        )


class AbstractMessageProducer(ABC):
    """消息生产者抽象基类, 屏蔽底层消息中间件差异"""

    @abstractmethod
    async def publish_task(self, payload: TaskPayload) -> None:
        """
        发布一条异步任务

        :param payload: 任务载荷
        :type payload: TaskPayload
        """
        ...


class RedisStreamProducer(AbstractMessageProducer):
    """基于 FastStream RedisBroker 的 Redis Streams 生产者实现"""

    def __init__(self, url: Optional[str] = None, stream: str = TASK_STREAM) -> None:
        """
        :param url: Redis 连接 URL, 为 None 时使用 settings.FASTSTREAM_REDIS_URL
            (由 REDIS_HOST/PORT/PASSWORD + 代码常量 db=1 拼接)
        :type url: Optional[str]
        :param stream: 目标 Redis Stream 名称
        :type stream: str
        """
        redis_url = url or settings.FASTSTREAM_REDIS_URL
        self._broker: RedisBroker = RedisBroker(redis_url)
        self._stream: str = stream
        self._connected: bool = False

    async def connect(self) -> None:
        """
        建立 Redis 连接 (幂等, 多次调用只连接一次)
        """
        if self._connected:
            return
        await self._broker.connect()
        self._connected = True

    async def publish_task(self, payload: TaskPayload) -> None:
        """
        将载荷序列化为 protobuf bytes 并发布到 Redis Stream

        :param payload: 任务载荷
        :type payload: TaskPayload
        """
        await self.connect()
        data: bytes = serialize_task_message(payload.model_dump())
        await self._broker.publish(data, stream=self._stream, maxlen=STREAM_MAXLEN)
        logger.info(
            "发布任务到 Stream: stream=%s, session_id=%s, agent_id=%s, q_seq=%d",
            self._stream,
            payload.session_id,
            payload.agent_id,
            payload.question_seq_id,
        )

    async def publish_json(self, payload: Dict[str, Any], stream: Optional[str] = None) -> None:
        """
        将字典以 JSON 字符串发布到指定 Stream (供 persist_stream 等内部 JSON 任务复用)

        :param payload: 任务字典
        :type payload: Dict[str, Any]
        :param stream: 目标 Stream, None 时用实例初始化的 stream
        :type stream: Optional[str]
        """
        await self.connect()
        target: str = stream or self._stream
        await self._broker.publish(json.dumps(payload, ensure_ascii=False), stream=target, maxlen=STREAM_MAXLEN)


def create_producer(broker_type: str = "redis") -> AbstractMessageProducer:
    """
    生产者工厂: 按 broker 类型返回对应实现, 默认返回 Redis Streams 生产者

    :param broker_type: 中间件类型, 当前仅支持 'redis'
    :type broker_type: str
    :return: 生产者实例
    :rtype: AbstractMessageProducer
    :raises ValueError: 不支持的 broker 类型时抛出
    """
    if broker_type == "redis":
        return RedisStreamProducer()
    raise ValueError(f"不支持的 broker 类型: {broker_type!r}")
