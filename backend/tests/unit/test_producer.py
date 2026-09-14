#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_producer.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 异步任务生产者单元测试 (TaskPayload.build + 发布 maxlen 上限)

from unittest.mock import AsyncMock, patch

from utils.constants import PERSIST_STREAM, STREAM_MAXLEN
from utils.producer import RedisStreamProducer, TaskPayload


class TestTaskPayload:
    """TaskPayload — 异步任务载荷"""

    def test_build_populates_fields(self) -> None:
        """验证 build 方法正确填充所有字段"""
        payload = TaskPayload.build(
            session_id="test-session-uuid",
            agent_id="customer_service",
            user_id=42,
            question_seq_id=7,
            question="你好",
            question_at=1718000000000,
            request_id="req-abc-123",
        )
        assert payload.session_id == "test-session-uuid"
        assert payload.agent_id == "customer_service"
        assert payload.user_id == 42
        assert payload.question_seq_id == 7
        assert payload.question == "你好"
        assert payload.question_at == 1718000000000
        assert payload.request_id == "req-abc-123"

    def test_build_omit_request_id(self) -> None:
        """验证不传 request_id 时使用空字符串默认值"""
        payload = TaskPayload.build(
            session_id="s1",
            agent_id="a1",
            user_id=1,
            question_seq_id=1,
            question="q",
            question_at=100,
        )
        assert isinstance(payload.request_id, str)


class TestPublishMaxlen:
    """RedisStreamProducer 发布参数 — maxlen 上限 (Stream 条目生命周期管理)"""

    async def test_publish_task_carries_maxlen(self) -> None:
        """验证 protobuf 任务发布携带 maxlen 硬上限"""
        payload = TaskPayload.build(
            session_id="s1",
            agent_id="a1",
            user_id=1,
            question_seq_id=1,
            question="q",
            question_at=100,
        )
        producer = RedisStreamProducer(url="redis://localhost:9/9")
        with (
            patch.object(producer, "connect", new=AsyncMock()),
            patch.object(producer._broker, "publish", new=AsyncMock()) as mocked_publish,
        ):
            await producer.publish_task(payload)

        assert mocked_publish.await_args.kwargs["maxlen"] == STREAM_MAXLEN

    async def test_publish_json_carries_maxlen(self) -> None:
        """验证 JSON 任务发布携带 maxlen 硬上限 (persist/webhook stream 复用同方法)"""
        producer = RedisStreamProducer(url="redis://localhost:9/9", stream=PERSIST_STREAM)
        with (
            patch.object(producer, "connect", new=AsyncMock()),
            patch.object(producer._broker, "publish", new=AsyncMock()) as mocked_publish,
        ):
            await producer.publish_json({"session_id": "s1"}, stream=PERSIST_STREAM)

        assert mocked_publish.await_args.kwargs["maxlen"] == STREAM_MAXLEN
        assert mocked_publish.await_args.kwargs["stream"] == PERSIST_STREAM
