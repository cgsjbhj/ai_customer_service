#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_consumer_main.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: 消费者进程入口装配冒烟测试 — 验证 build_app 装配全部业务消费者订阅, 全程不连接 Redis

from typing import Any, Callable, Dict, List
from unittest.mock import AsyncMock

import pytest
from faststream import FastStream
from faststream.redis import RedisBroker

from consumer.main import _STALE_PENDING_MS, _purge_stale_pending, build_app
from utils.constants import (
    CONSUMER_GROUP,
    KNOWLEDGE_IMPORT_GROUP,
    KNOWLEDGE_IMPORT_STREAM,
    PERSIST_GROUP,
    PERSIST_STREAM,
    TASK_STREAM,
)


@pytest.fixture
def spy_subscriber(monkeypatch: pytest.MonkeyPatch) -> List[Dict[str, Any]]:
    """
    将 RedisBroker.subscriber 替换为记录型探针, 捕获每次订阅注册的配置且不建立 Redis 连接

    :param monkeypatch: pytest 内置 monkeypatch fixture
    :type monkeypatch: pytest.MonkeyPatch
    :return: 全部 subscriber 注册调用的参数记录
    :rtype: List[Dict[str, Any]]
    """
    calls: List[Dict[str, Any]] = []

    def _spy(_self: RedisBroker, **kwargs: Any) -> Callable[[Any], Any]:
        calls.append(kwargs)
        return lambda handler: handler

    monkeypatch.setattr(RedisBroker, "subscriber", _spy)
    return calls


def test_build_app_registers_all_business_consumers(spy_subscriber: List[Dict[str, Any]]) -> None:
    """
    验证 build_app 装配三个业务消费者订阅 (AgentTask / ConversationPersist / KnowledgeImport) 且返回 FastStream

    :param spy_subscriber: 记录 subscriber 注册调用的探针列表
    :type spy_subscriber: List[Dict[str, Any]]
    :return: None
    :rtype: None
    """
    app = build_app()

    # 基线: build_app 不抛异常、返回 FastStream、且注册了恰好 3 个订阅 (覆盖三个业务队列)。
    assert isinstance(app, FastStream)
    assert len(spy_subscriber) == 3

    # 装配正确性强契约: 三个业务队列的 (stream, group) 拓扑必须全部挂载到底层 broker。
    # 选 (name, group) 二元组而非仅 name —— group 错配会让消息被错误的 worker 组消费,
    # 与 stream 名错配同等致命, 因此 group 必须一并纳入断言。
    subscribed_pairs = {(call["stream"].name, call["stream"].group) for call in spy_subscriber}
    assert subscribed_pairs == {
        (TASK_STREAM, CONSUMER_GROUP),
        (PERSIST_STREAM, PERSIST_GROUP),
        (KNOWLEDGE_IMPORT_STREAM, KNOWLEDGE_IMPORT_GROUP),
    }


async def test_purge_stale_pending_only_xacks_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    _purge_stale_pending 只 XACK idle > _STALE_PENDING_MS 的消息, 保留新消息并关闭 client

    :param monkeypatch: pytest monkeypatch fixture
    :type monkeypatch: pytest.MonkeyPatch
    :return: None
    :rtype: None
    """
    new_id = b"new-1"
    stale_id = b"stale-1"
    mock_client = AsyncMock()
    mock_client.xpending_range = AsyncMock(
        return_value=[
            {"message_id": new_id, "time_since_delivered": 1000},
            {"message_id": stale_id, "time_since_delivered": _STALE_PENDING_MS + 1},
        ]
    )
    mock_client.xack = AsyncMock()
    monkeypatch.setattr("consumer.main.aioredis.from_url", lambda _url: mock_client)

    await _purge_stale_pending()

    # 两个目标 stream 各查一次 pending
    assert mock_client.xpending_range.await_count == 2
    # 每个 stream 只 xack stale_id (新消息保留在 PEL)
    assert mock_client.xack.await_count == 2
    for call in mock_client.xack.call_args_list:
        assert stale_id in call.args
        assert new_id not in call.args
    mock_client.aclose.assert_awaited_once()
