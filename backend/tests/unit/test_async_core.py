#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_async_core.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 异步任务核心组件单元测试 — protobuf 序列化/反序列化 & 常量一致性

import time

from utils.constants import (
    CONSUMER_GROUP,
    DEFAULT_REDIS_URL,
    TASK_STREAM,
    UNREAD_KEY_PREFIX,
    UNREAD_TTL,
)
from utils.serializers import deserialize_task_message, serialize_task_message

# ──────────────────────────────────────────────
# 常量测试
# ──────────────────────────────────────────────


def test_constants_values() -> None:
    """验证 utils.constants 各字段值符合预期"""
    assert TASK_STREAM == "task_stream"
    assert CONSUMER_GROUP == "gm-workers"
    assert DEFAULT_REDIS_URL == "redis://:foobared@127.0.0.1:6379/1"
    assert UNREAD_KEY_PREFIX == "answer:unread:"
    assert UNREAD_TTL == 600


def test_constants_consumer_producer_agreement() -> None:
    """验证 consumer.py 和 producer.py 导入的是同一份常量"""
    from utils.consumer import (
        CONSUMER_GROUP as C_CONSUMER_GROUP,
        TASK_STREAM as C_TASK_STREAM,
        UNREAD_KEY_PREFIX as C_UNREAD_KEY_PREFIX,
        UNREAD_TTL as C_UNREAD_TTL,
    )
    from utils.producer import TASK_STREAM as P_TASK_STREAM

    assert C_TASK_STREAM is TASK_STREAM
    assert C_CONSUMER_GROUP is CONSUMER_GROUP
    assert C_UNREAD_KEY_PREFIX is UNREAD_KEY_PREFIX
    assert C_UNREAD_TTL is UNREAD_TTL
    assert P_TASK_STREAM is TASK_STREAM


# ──────────────────────────────────────────────
# Protobuf 序列化/反序列化
# ──────────────────────────────────────────────

SAMPLE_PAYLOAD = {
    "session_id": "test-session-uuid-12345",
    "agent_id": "customer_service",
    "user_id": 42,
    "question_seq_id": 7,
    "question": "你好，请问你们支持退款吗？",
    "question_at": 1718000000000,
    "request_id": "req-abc-def-ghi",
}


def test_serialize_deserialize_roundtrip() -> None:
    """验证 protobuf 序列化 → 反序列化前后字段一致"""
    # 序列化
    raw = serialize_task_message(SAMPLE_PAYLOAD)
    assert isinstance(raw, bytes)
    assert len(raw) > 0

    # 反序列化
    msg = deserialize_task_message(raw)
    assert msg.session_id == SAMPLE_PAYLOAD["session_id"]
    assert msg.agent_id == SAMPLE_PAYLOAD["agent_id"]
    assert msg.user_id == SAMPLE_PAYLOAD["user_id"]
    assert msg.question_seq_id == SAMPLE_PAYLOAD["question_seq_id"]
    assert msg.question == SAMPLE_PAYLOAD["question"]
    assert msg.question_at == SAMPLE_PAYLOAD["question_at"]
    assert msg.request_id == SAMPLE_PAYLOAD["request_id"]


def test_serialize_speed() -> None:
    """验证 protobuf 序列化速度（< 1ms）"""
    iterations = 1000
    start = time.perf_counter()
    for _ in range(iterations):
        serialize_task_message(SAMPLE_PAYLOAD)
    elapsed = (time.perf_counter() - start) * 1000  # ms
    avg = elapsed / iterations
    # 单次序列化应远小于 1ms
    assert avg < 1.0, f"序列化平均耗时 {avg:.4f}ms，超过 1ms 阈值"


def test_deserialize_speed() -> None:
    """验证 protobuf 反序列化速度（< 1ms）"""
    raw = serialize_task_message(SAMPLE_PAYLOAD)
    iterations = 1000
    start = time.perf_counter()
    for _ in range(iterations):
        deserialize_task_message(raw)
    elapsed = (time.perf_counter() - start) * 1000  # ms
    avg = elapsed / iterations
    assert avg < 1.0, f"反序列化平均耗时 {avg:.4f}ms，超过 1ms 阈值"


def test_protobuf_wire_size() -> None:
    """验证 protobuf 序列化后的字节大小（应远小于同等 JSON）"""
    import json

    raw_proto = serialize_task_message(SAMPLE_PAYLOAD)
    raw_json = json.dumps(SAMPLE_PAYLOAD, ensure_ascii=False).encode("utf-8")

    proto_size = len(raw_proto)
    json_size = len(raw_json)
    # protobuf 应明显小于 JSON
    assert proto_size < json_size, (
        f"Protobuf {proto_size}B 应小于 JSON {json_size}B"
    )


def test_empty_fields_roundtrip() -> None:
    """验证空字段也能完整传输（边缘情况）"""
    empty_payload = {
        "session_id": "",
        "agent_id": "",
        "user_id": 0,
        "question_seq_id": 0,
        "question": "",
        "question_at": 0,
        "request_id": "",
    }
    raw = serialize_task_message(empty_payload)
    msg = deserialize_task_message(raw)
    assert msg.session_id == ""
    assert msg.agent_id == ""
    assert msg.user_id == 0
    assert msg.question_seq_id == 0
    assert msg.question == ""
    assert msg.question_at == 0
    assert msg.request_id == ""
