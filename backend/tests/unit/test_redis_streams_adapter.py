#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_redis_streams_adapter.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: Redis Streams Broker 适配器单元测试

from typing import (
    Any,
    Awaitable,
    Callable,
    ClassVar,
    Dict,
    List,
    Optional,
    cast,
    get_type_hints,
)
from unittest.mock import AsyncMock, Mock, patch

import pytest
from faststream.exceptions import RejectMessage
from faststream.middlewares.acknowledgement.config import AckPolicy
from faststream.redis import RedisBroker, StreamSub

from consumer.base_consumer import BaseConsumer, ConsumerResult
from consumer.broker_adapter import BrokerAdapter
from consumer.queue_names import (
    AGENT_TASK_QUEUE,
    CHAT_INCREMENTAL_QUEUE,
    CONVERSATION_PERSIST_QUEUE,
    KNOWLEDGE_IMPORT_QUEUE,
    WEBHOOK_AGENT_TASK_QUEUE,
)
from consumer.redis_streams_adapter import (
    REDIS_STREAM_POLLING_INTERVAL_MS,
    RedisStreamsAdapter,
    build_message_digest,
    build_redis_stream_topologies,
    decode_raw_message,
)
from utils.constants import (
    CHAT_INCREMENTAL_GROUP,
    CHAT_INCREMENTAL_STREAM,
    CONSUMER_GROUP,
    KNOWLEDGE_IMPORT_GROUP,
    KNOWLEDGE_IMPORT_STREAM,
    PERSIST_GROUP,
    PERSIST_STREAM,
    TASK_STREAM,
    WEBHOOK_GROUP,
    WEBHOOK_TASK_STREAM,
)


class ResultConsumer(BaseConsumer):
    """返回指定消费结果并记录原始消息的测试消费者。"""

    queue_name: ClassVar[str] = AGENT_TASK_QUEUE
    max_workers: ClassVar[int] = 3

    def __init__(self, result: ConsumerResult) -> None:
        """
        初始化指定结果的测试消费者
        :param result: consume 方法应返回的消费结果
        :type result: ConsumerResult
        :return: None
        :rtype: None
        """
        super().__init__()
        self.result = result
        self.raw_messages: List[bytes] = []

    async def process_message(self, payload: Any) -> None:
        """
        实现抽象业务处理契约
        :param payload: 解包后的业务载荷
        :type payload: Any
        :return: None
        :rtype: None
        """

    async def consume(self, raw_message: bytes) -> ConsumerResult:
        """
        记录原始消息并返回预设消费结果
        :param raw_message: 原始消息字节
        :type raw_message: bytes
        :return: 预设消费结果
        :rtype: ConsumerResult
        """
        self.raw_messages.append(raw_message)
        return self.result


class PersistResultConsumer(ResultConsumer):
    """使用对话持久化逻辑队列的测试消费者。"""

    queue_name: ClassVar[str] = CONVERSATION_PERSIST_QUEUE
    max_workers: ClassVar[int] = 1


class RecordingSubscriber:
    """记录 FastStream 动态注册处理函数的测试订阅器。"""

    def __init__(self) -> None:
        """
        初始化测试订阅器
        :return: None
        :rtype: None
        """
        self.handler: Optional[Callable[[bytes], Awaitable[None]]] = None

    def __call__(self, handler: Callable[[bytes], Awaitable[None]]) -> Callable[[bytes], Awaitable[None]]:
        """
        记录订阅处理函数
        :param handler: FastStream subscriber 处理函数
        :type handler: Callable[[bytes], Awaitable[None]]
        :return: 原订阅处理函数
        :rtype: Callable[[bytes], Awaitable[None]]
        """
        self.handler = handler
        return handler


class RecordingBroker:
    """记录 subscriber 配置且不建立 Redis 连接的测试 Broker。"""

    def __init__(self) -> None:
        """
        初始化测试 Broker
        :return: None
        :rtype: None
        """
        self.subscription_calls: List[Dict[str, Any]] = []
        self.subscribers: List[RecordingSubscriber] = []
        self.start = AsyncMock()
        self.stop = AsyncMock()

    def subscriber(self, **kwargs: Any) -> RecordingSubscriber:
        """
        记录一次 FastStream subscriber 注册
        :param kwargs: subscriber 注册参数
        :type kwargs: Any
        :return: 用于接收处理函数的测试订阅器
        :rtype: RecordingSubscriber
        """
        subscriber = RecordingSubscriber()
        self.subscription_calls.append(kwargs)
        self.subscribers.append(subscriber)
        return subscriber


def create_adapter(recording_broker: RecordingBroker) -> RedisStreamsAdapter:
    """
    使用记录型 Broker 创建 Redis Streams 适配器
    :param recording_broker: 不连接 Redis 的测试 Broker
    :type recording_broker: RecordingBroker
    :return: Redis Streams 适配器
    :rtype: RedisStreamsAdapter
    """
    return RedisStreamsAdapter(broker=cast(RedisBroker, recording_broker))


def get_registered_handler(recording_broker: RecordingBroker, index: int = 0) -> Callable[[bytes], Awaitable[None]]:
    """
    获取指定位置已注册的 subscriber 处理函数
    :param recording_broker: 记录订阅的测试 Broker
    :type recording_broker: RecordingBroker
    :param index: 订阅位置
    :type index: int
    :return: 已注册处理函数
    :rtype: Callable[[bytes], Awaitable[None]]
    """
    handler = recording_broker.subscribers[index].handler
    assert handler is not None
    return handler


def test_broker_adapter_contract_has_no_redis_types() -> None:
    """
    验证通用 Broker Adapter 接口仅暴露 BaseConsumer 和生命周期返回类型
    :return: None
    :rtype: None
    """
    register_hints = get_type_hints(BrokerAdapter.register_consumer)
    start_hints = get_type_hints(BrokerAdapter.start)
    stop_hints = get_type_hints(BrokerAdapter.stop)

    assert register_hints == {"consumer": BaseConsumer, "return": type(None)}
    assert start_hints == {"return": type(None)}
    assert stop_hints == {"return": type(None)}
    assert "redis" not in BrokerAdapter.__module__.lower()


def test_redis_topologies_preserve_existing_streams_groups_and_process_names() -> None:
    """
    验证五个逻辑队列映射到现有 Stream、消费者组和进程唯一名称
    :return: None
    :rtype: None
    """
    topologies = build_redis_stream_topologies(process_id=321)

    assert set(topologies) == {
        AGENT_TASK_QUEUE,
        CONVERSATION_PERSIST_QUEUE,
        KNOWLEDGE_IMPORT_QUEUE,
        WEBHOOK_AGENT_TASK_QUEUE,
        CHAT_INCREMENTAL_QUEUE,
    }
    assert (
        topologies[AGENT_TASK_QUEUE].stream_name,
        topologies[AGENT_TASK_QUEUE].group_name,
        topologies[AGENT_TASK_QUEUE].consumer_name,
    ) == (TASK_STREAM, CONSUMER_GROUP, "gm-worker-321")
    assert (
        topologies[CONVERSATION_PERSIST_QUEUE].stream_name,
        topologies[CONVERSATION_PERSIST_QUEUE].group_name,
        topologies[CONVERSATION_PERSIST_QUEUE].consumer_name,
    ) == (PERSIST_STREAM, PERSIST_GROUP, "gm-persist-worker-321")
    assert (
        topologies[KNOWLEDGE_IMPORT_QUEUE].stream_name,
        topologies[KNOWLEDGE_IMPORT_QUEUE].group_name,
        topologies[KNOWLEDGE_IMPORT_QUEUE].consumer_name,
    ) == (KNOWLEDGE_IMPORT_STREAM, KNOWLEDGE_IMPORT_GROUP, "gm-knowledge-worker-321")
    assert (
        topologies[WEBHOOK_AGENT_TASK_QUEUE].stream_name,
        topologies[WEBHOOK_AGENT_TASK_QUEUE].group_name,
        topologies[WEBHOOK_AGENT_TASK_QUEUE].consumer_name,
    ) == (WEBHOOK_TASK_STREAM, WEBHOOK_GROUP, "gm-webhook-worker-321")
    assert (
        topologies[CHAT_INCREMENTAL_QUEUE].stream_name,
        topologies[CHAT_INCREMENTAL_QUEUE].group_name,
        topologies[CHAT_INCREMENTAL_QUEUE].consumer_name,
    ) == (CHAT_INCREMENTAL_STREAM, CHAT_INCREMENTAL_GROUP, "gm-chat-incremental-worker-321")

    for topology in topologies.values():
        assert topology.polling_interval == REDIS_STREAM_POLLING_INTERVAL_MS
        assert topology.min_idle_time is None


def test_topology_creates_stream_subscription_without_pel_autoclaim() -> None:
    """
    验证 Redis 拓扑生成消费者组订阅且不启用 PEL 自动领取
    :return: None
    :rtype: None
    """
    topology = build_redis_stream_topologies(process_id=321)[AGENT_TASK_QUEUE]

    subscription = topology.create_subscription()

    assert isinstance(subscription, StreamSub)
    assert subscription.name == TASK_STREAM
    assert subscription.group == CONSUMER_GROUP
    assert subscription.consumer == "gm-worker-321"
    assert subscription.polling_interval == REDIS_STREAM_POLLING_INTERVAL_MS
    assert subscription.min_idle_time is None
    assert subscription.batch is False


def test_register_consumers_uses_single_broker_and_native_concurrency() -> None:
    """
    验证多个消费者注册到同一 Broker 且 max_workers 直接映射到 FastStream
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    adapter = create_adapter(recording_broker)

    adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))
    adapter.register_consumer(PersistResultConsumer(ConsumerResult.SUCCESS))

    assert adapter.broker is recording_broker
    assert len(recording_broker.subscription_calls) == 2
    assert recording_broker.subscription_calls[0]["max_workers"] == 3
    assert recording_broker.subscription_calls[1]["max_workers"] == 1
    for call in recording_broker.subscription_calls:
        assert call["ack_policy"] is AckPolicy.REJECT_ON_ERROR
        assert call["decoder"] is decode_raw_message
        assert isinstance(call["stream"], StreamSub)


def test_register_consumer_rejects_unknown_topology() -> None:
    """
    验证未配置 Redis 拓扑的逻辑队列不能注册
    :return: None
    :rtype: None
    """

    class UnknownQueueConsumer(ResultConsumer):
        """使用未知逻辑队列的测试消费者。"""

        queue_name: ClassVar[str] = "unknown"

    adapter = create_adapter(RecordingBroker())

    with pytest.raises(ValueError, match="未配置 Redis Streams 拓扑"):
        adapter.register_consumer(UnknownQueueConsumer(ConsumerResult.SUCCESS))


def test_register_consumer_rejects_duplicate_queue() -> None:
    """
    验证同一逻辑队列不会在单一 Broker 上重复注册
    :return: None
    :rtype: None
    """
    adapter = create_adapter(RecordingBroker())
    adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))

    with pytest.raises(ValueError, match="Redis Streams 逻辑队列已注册"):
        adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))


async def test_success_result_returns_for_native_xack() -> None:
    """
    验证成功结果正常返回以触发 REJECT_ON_ERROR 策略的原生 XACK
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    adapter = create_adapter(recording_broker)
    consumer = ResultConsumer(ConsumerResult.SUCCESS)
    adapter.register_consumer(consumer)
    handler = get_registered_handler(recording_broker)

    await handler((b"successful-message", "1-0"))

    assert consumer.raw_messages == [b"successful-message"]
    assert recording_broker.subscription_calls[0]["ack_policy"] is AckPolicy.REJECT_ON_ERROR


async def test_retry_result_raises_reject_to_leave_message_in_pel() -> None:
    """
    验证瞬时失败转换为 Redis 无 XACK 的 RejectMessage 并保留 PEL
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.RETRY))
    handler = get_registered_handler(recording_broker)

    with pytest.raises(RejectMessage):
        await handler((b"retry-message", "2-0"))


async def test_drop_result_logs_limited_digest_and_returns_for_xack() -> None:
    """
    验证永久失败仅记录受限摘要并正常返回以触发 XACK
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.DROP))
    handler = get_registered_handler(recording_broker)
    raw_message = b"sensitive-customer-message"

    with patch("consumer.redis_streams_adapter.logger") as mocked_logger:
        bound_logger = Mock()
        mocked_logger.bind.return_value = bound_logger

        await handler((raw_message, "3-0"))

    assert mocked_logger.bind.call_args.kwargs == {
        "queue_name": AGENT_TASK_QUEUE,
        "raw_message_size": len(raw_message),
        "message_digest": build_message_digest(raw_message),
    }
    assert raw_message not in mocked_logger.mock_calls
    bound_logger.warning.assert_called_once_with("永久失败消息已丢弃并确认")


async def test_success_result_deletes_stream_entry() -> None:
    """
    验证消费成功 (SUCCESS) 后 XDEL 删除 stream 条目 (条目生命周期管理)
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    fake_connection = AsyncMock()
    recording_broker._connection = fake_connection  # type: ignore[attr-defined]
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))
    handler = get_registered_handler(recording_broker)

    await handler((b"successful-message", "42-0"))

    fake_connection.xdel.assert_awaited_once_with(TASK_STREAM, "42-0")


async def test_drop_result_deletes_stream_entry() -> None:
    """
    验证永久失败丢弃 (DROP) 后同样 XDEL 删除 stream 条目
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    fake_connection = AsyncMock()
    recording_broker._connection = fake_connection  # type: ignore[attr-defined]
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.DROP))
    handler = get_registered_handler(recording_broker)

    await handler((b"dropped-message", "43-0"))

    fake_connection.xdel.assert_awaited_once_with(TASK_STREAM, "43-0")


async def test_retry_result_keeps_stream_entry() -> None:
    """
    验证待重试 (RETRY) 消息的 stream 条目保留不删 (等待未来重投机制)
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    fake_connection = AsyncMock()
    recording_broker._connection = fake_connection  # type: ignore[attr-defined]
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.RETRY))
    handler = get_registered_handler(recording_broker)

    with pytest.raises(RejectMessage):
        await handler((b"retry-message", "44-0"))

    fake_connection.xdel.assert_not_awaited()


async def test_xdel_failure_does_not_block_ack_flow() -> None:
    """
    验证 XDEL 失败仅记 warning 不抛异常 (不阻断 XACK 确认流程)
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    fake_connection = AsyncMock()
    fake_connection.xdel = AsyncMock(side_effect=ConnectionError("redis down"))
    recording_broker._connection = fake_connection  # type: ignore[attr-defined]
    adapter = create_adapter(recording_broker)
    adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))
    handler = get_registered_handler(recording_broker)

    await handler((b"successful-message", "45-0"))

    fake_connection.xdel.assert_awaited_once()


async def test_decode_raw_message_keeps_bytes_unchanged() -> None:
    """
    验证 Redis decoder 不提前解包业务消息字节
    :return: None
    :rtype: None
    """
    message = Mock()
    message.body = b"raw-message"
    message.raw_message = {"message_ids": [b"100-1"]}

    result = await decode_raw_message(message)

    assert result == (b"raw-message", "100-1")


class TestDecodeViaRealParser:
    """经真实 RedisStreamParser 链路验证 decoder 提取条目 ID (审查 C1 回归防护)。

    StreamMessage.message_id 是 FastStream 生成的随机 UUID, 不是 Redis Stream 条目 ID;
    条目 ID 只存在于 raw_message["message_ids"] 中。
    """

    @staticmethod
    async def _parse_real_stream_message(entry_id: bytes, body: bytes):
        """用真实 parser 解析 XREADGROUP 原始响应形态的条目"""
        from faststream.redis.parser.binary import BinaryMessageFormatV1
        from faststream.redis.parser.parsers import RedisStreamParser, SimpleParserConfig

        raw = {
            "message_ids": [entry_id],
            "data": {b"__data__": body},
            "channel": TASK_STREAM,
        }
        parser = RedisStreamParser(SimpleParserConfig(message_format=BinaryMessageFormatV1))
        return await parser.parse_message(raw)

    async def test_decode_returns_real_entry_id_not_uuid(self) -> None:
        """decoder 返回的条目 ID 必须来自 raw_message 而非 message_id (随机 UUID)"""
        msg = await self._parse_real_stream_message(b"1757347200000-5", b"raw-body-bytes")

        # 前置事实: parser 生成的 message_id 是随机 UUID, 与条目 ID 不同
        assert msg.message_id != "1757347200000-5"

        body, entry_id = await decode_raw_message(msg)
        assert body == b"raw-body-bytes"
        assert entry_id == "1757347200000-5"

    async def test_handler_xdels_real_entry_id_end_to_end(self) -> None:
        """端到端: 真实 parser → decoder → handler → XDEL 使用真实条目 ID"""
        recording_broker = RecordingBroker()
        fake_connection = AsyncMock()
        recording_broker._connection = fake_connection  # type: ignore[attr-defined]
        adapter = create_adapter(recording_broker)
        adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))
        handler = get_registered_handler(recording_broker)

        msg = await self._parse_real_stream_message(b"1757347200000-5", b"successful-message")
        decoded = await decode_raw_message(msg)
        await handler(decoded)

        fake_connection.xdel.assert_awaited_once_with(TASK_STREAM, "1757347200000-5")

    async def test_malformed_raw_message_yields_empty_entry_id(self) -> None:
        """raw_message 形态异常 (非 dict / 无 message_ids): 返回空条目 ID, 不抛异常"""
        message = Mock(spec=["body", "raw_message"])
        message.body = b"raw-message"
        message.raw_message = "malformed"

        _, entry_id = await decode_raw_message(message)
        assert entry_id == ""

    async def test_empty_entry_id_skips_xdel(self) -> None:
        """空条目 ID: 跳过 XDEL 不产生无效 Redis 调用"""
        recording_broker = RecordingBroker()
        fake_connection = AsyncMock()
        recording_broker._connection = fake_connection  # type: ignore[attr-defined]
        adapter = create_adapter(recording_broker)
        adapter.register_consumer(ResultConsumer(ConsumerResult.SUCCESS))
        handler = get_registered_handler(recording_broker)

        await handler((b"successful-message", ""))

        fake_connection.xdel.assert_not_awaited()


async def test_decode_raw_message_rejects_non_bytes_body() -> None:
    """
    验证 Redis decoder 拒绝非字节消息体
    :return: None
    :rtype: None
    """
    message = Mock()
    message.body = "decoded-too-early"

    with pytest.raises(TypeError, match="原始消息体必须是 bytes"):
        await decode_raw_message(message)


async def test_adapter_lifecycle_delegates_to_same_broker() -> None:
    """
    验证适配器启动和停止同一个进程级 Broker
    :return: None
    :rtype: None
    """
    recording_broker = RecordingBroker()
    adapter = create_adapter(recording_broker)

    await adapter.start()
    await adapter.stop()

    recording_broker.start.assert_awaited_once_with()
    recording_broker.stop.assert_awaited_once_with()


def test_adapter_owns_real_redis_broker_by_default() -> None:
    """
    验证未注入 Broker 时适配器仅创建一个 FastStream RedisBroker
    :return: None
    :rtype: None
    """
    adapter = RedisStreamsAdapter(redis_url="redis://localhost:6379/15")

    assert isinstance(adapter.broker, RedisBroker)
