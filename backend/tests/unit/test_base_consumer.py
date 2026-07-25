#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_base_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 中间件无关基础消费者契约单元测试

import asyncio
from typing import Any, ClassVar, Optional
from unittest.mock import Mock, patch

import pytest

from consumer.base_consumer import (
    BaseConsumer,
    ConsumerError,
    ConsumerResult,
    PermanentConsumerError,
    TransientConsumerError,
)


class RecordingConsumer(BaseConsumer):
    """记录业务载荷的测试消费者。"""

    queue_name: ClassVar[str] = "recording"
    max_workers: ClassVar[int] = 2

    def __init__(self) -> None:
        """
        初始化测试消费者
        :return: None
        :rtype: None
        """
        super().__init__()
        self.processed_payload: Optional[Any] = None
        self.process_error: Optional[BaseException] = None

    async def process_message(self, payload: Any) -> None:
        """
        记录业务载荷或抛出测试异常
        :param payload: 解包后的业务载荷
        :type payload: Any
        :return: None
        :rtype: None
        """
        self.processed_payload = payload
        if self.process_error is not None:
            raise self.process_error


class DecodingConsumer(RecordingConsumer):
    """覆盖消息解包行为的测试消费者。"""

    def unpack_message(self, raw_message: bytes) -> str:
        """
        将原始消息解码为文本
        :param raw_message: 原始消息字节
        :type raw_message: bytes
        :return: 解码后的文本
        :rtype: str
        """
        return raw_message.decode("utf-8")


class UnpackFailureConsumer(RecordingConsumer):
    """模拟消息解包失败的测试消费者。"""

    def unpack_message(self, raw_message: bytes) -> Any:
        """
        抛出指定的解包异常
        :param raw_message: 原始消息字节
        :type raw_message: bytes
        :return: 不返回业务载荷
        :rtype: Any
        :raises BaseException: 始终抛出测试配置的异常
        """
        raise self.process_error or ValueError("invalid message")


def test_consumer_result_values_define_ack_semantics() -> None:
    """
    验证消费结果明确表示成功、重试和丢弃语义
    :return: None
    :rtype: None
    """
    assert ConsumerResult.SUCCESS.value == "success"
    assert ConsumerResult.RETRY.value == "retry"
    assert ConsumerResult.DROP.value == "drop"


def test_consumer_exceptions_share_common_base() -> None:
    """
    验证永久和瞬时异常属于统一消费异常体系
    :return: None
    :rtype: None
    """
    assert issubclass(PermanentConsumerError, ConsumerError)
    assert issubclass(TransientConsumerError, ConsumerError)


def test_base_consumer_cannot_be_instantiated() -> None:
    """
    验证未实现业务处理方法的基础消费者不可实例化
    :return: None
    :rtype: None
    """
    with pytest.raises(TypeError):
        BaseConsumer()


@pytest.mark.parametrize("queue_name", [None, 1])
def test_queue_name_requires_string(queue_name: Any) -> None:
    """
    验证逻辑队列名必须是字符串
    :param queue_name: 无效逻辑队列名
    :type queue_name: Any
    :return: None
    :rtype: None
    """

    class InvalidQueueConsumer(RecordingConsumer):
        """声明无效逻辑队列类型的测试消费者。"""

        pass

    InvalidQueueConsumer.queue_name = queue_name

    with pytest.raises(TypeError, match="queue_name 必须是字符串"):
        InvalidQueueConsumer()


@pytest.mark.parametrize("queue_name", ["", "   "])
def test_queue_name_rejects_blank_value(queue_name: str) -> None:
    """
    验证逻辑队列名不接受空值
    :param queue_name: 空逻辑队列名
    :type queue_name: str
    :return: None
    :rtype: None
    """

    class BlankQueueConsumer(RecordingConsumer):
        """声明空逻辑队列名的测试消费者。"""

        pass

    BlankQueueConsumer.queue_name = queue_name

    with pytest.raises(ValueError, match="queue_name 不能为空"):
        BlankQueueConsumer()


@pytest.mark.parametrize("max_workers", [None, 1.5, "1", True])
def test_max_workers_requires_integer(max_workers: Any) -> None:
    """
    验证最大并发数必须是非布尔整数
    :param max_workers: 无效最大并发数
    :type max_workers: Any
    :return: None
    :rtype: None
    """

    class InvalidWorkersConsumer(RecordingConsumer):
        """声明无效最大并发数类型的测试消费者。"""

        pass

    InvalidWorkersConsumer.max_workers = max_workers

    with pytest.raises(TypeError, match="max_workers 必须是整数"):
        InvalidWorkersConsumer()


@pytest.mark.parametrize("max_workers", [0, -1])
def test_max_workers_requires_positive_value(max_workers: int) -> None:
    """
    验证最大并发数必须大于零
    :param max_workers: 非正最大并发数
    :type max_workers: int
    :return: None
    :rtype: None
    """

    class NonPositiveWorkersConsumer(RecordingConsumer):
        """声明非正最大并发数的测试消费者。"""

        pass

    NonPositiveWorkersConsumer.max_workers = max_workers

    with pytest.raises(ValueError, match="max_workers 必须大于 0"):
        NonPositiveWorkersConsumer()


async def test_consume_uses_raw_bytes_as_default_payload() -> None:
    """
    验证默认解包行为将原始字节传给业务处理方法
    :return: None
    :rtype: None
    """
    consumer = RecordingConsumer()
    raw_message = b"raw-message"

    result = await consumer.consume(raw_message)

    assert result is ConsumerResult.SUCCESS
    assert consumer.processed_payload is raw_message


async def test_consume_uses_custom_unpack_result() -> None:
    """
    验证统一入口把自定义解包结果传给业务处理方法
    :return: None
    :rtype: None
    """
    consumer = DecodingConsumer()

    result = await consumer.consume("消息".encode())

    assert result is ConsumerResult.SUCCESS
    assert consumer.processed_payload == "消息"


async def test_consume_maps_unpack_failure_to_drop_without_sensitive_payload() -> None:
    """
    验证解包失败映射为丢弃且日志不包含完整敏感载荷
    :return: None
    :rtype: None
    """
    consumer = UnpackFailureConsumer()
    raw_message = b"secret-customer-message"

    with patch("consumer.base_consumer.logger") as mocked_logger:
        bound_logger = Mock()
        mocked_logger.bind.return_value = bound_logger

        result = await consumer.consume(raw_message)

    assert result is ConsumerResult.DROP
    assert consumer.processed_payload is None
    bind_kwargs = mocked_logger.bind.call_args.kwargs
    assert bind_kwargs == {
        "queue_name": "recording",
        "failure_stage": "unpack",
        "exception_type": "ValueError",
        "raw_message_size": len(raw_message),
    }
    assert raw_message not in mocked_logger.mock_calls
    # 生产侧调用链为 logger.bind(...).opt(exception=True).warning(...), 多一层 opt 以输出异常堆栈
    bound_logger.opt.return_value.warning.assert_called_once_with("消费者消息解包失败")


async def test_consume_maps_permanent_error_to_drop() -> None:
    """
    验证永久业务失败映射为丢弃结果
    :return: None
    :rtype: None
    """
    consumer = RecordingConsumer()
    consumer.process_error = PermanentConsumerError("invalid contract")

    result = await consumer.consume(b"message")

    assert result is ConsumerResult.DROP


async def test_consume_maps_transient_error_to_retry() -> None:
    """
    验证瞬时业务失败映射为重试结果
    :return: None
    :rtype: None
    """
    consumer = RecordingConsumer()
    consumer.process_error = TransientConsumerError("database unavailable")

    result = await consumer.consume(b"message")

    assert result is ConsumerResult.RETRY


async def test_consume_maps_unknown_error_to_retry() -> None:
    """
    验证未知异常默认映射为重试而不会误判成功
    :return: None
    :rtype: None
    """
    consumer = RecordingConsumer()
    consumer.process_error = RuntimeError("unexpected failure")

    result = await consumer.consume(b"message")

    assert result is ConsumerResult.RETRY


async def test_consume_propagates_process_cancellation() -> None:
    """
    验证业务处理阶段的取消异常继续传播
    :return: None
    :rtype: None
    """
    consumer = RecordingConsumer()
    consumer.process_error = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await consumer.consume(b"message")


async def test_consume_propagates_unpack_cancellation() -> None:
    """
    验证消息解包阶段的取消异常继续传播
    :return: None
    :rtype: None
    """
    consumer = UnpackFailureConsumer()
    consumer.process_error = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await consumer.consume(b"message")
