#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_business_consumers.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 三个迁移后业务消费者的消息契约、业务处理与失败语义测试

import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from consumer.agent_task_consumer import AgentTaskConsumer
from consumer.base_consumer import ConsumerResult
from consumer.conversation_persistence_consumer import ConversationPersistenceConsumer
from consumer.knowledge_import_consumer import KnowledgeImportConsumer
from consumer.queue_names import (
    AGENT_TASK_QUEUE,
    CONVERSATION_PERSIST_QUEUE,
    KNOWLEDGE_IMPORT_QUEUE,
)
from utils.serializers import serialize_task_message


class AsyncSessionContext:
    """提供可注入消费者的异步数据库会话上下文。"""

    def __init__(self) -> None:
        """
        初始化测试数据库会话
        :return: None
        :rtype: None
        """
        self.session = MagicMock()
        self.session.commit = AsyncMock()

    async def __aenter__(self) -> Any:
        """
        返回测试数据库会话
        :return: 测试数据库会话
        :rtype: Any
        """
        return self.session

    async def __aexit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """
        退出测试数据库会话上下文
        :param exc_type: 异常类型
        :type exc_type: Any
        :param exc_value: 异常值
        :type exc_value: Any
        :param traceback: 异常调用栈
        :type traceback: Any
        :return: None
        :rtype: None
        """


def build_agent_task() -> bytes:
    """
    构建有效 Agent Protobuf 任务
    :return: Agent 任务字节串
    :rtype: bytes
    """
    return serialize_task_message(
        {
            "session_id": "session-1",
            "agent_id": "customer_service",
            "user_id": 7,
            "question_seq_id": 2,
            "question": "退款规则是什么？",
            "question_at": 100,
            "request_id": "request-1",
            "callback_url": "https://example.com/callback",
        }
    )


def build_knowledge_task(file_path: Path) -> bytes:
    """
    构建有效知识导入 JSON 任务
    :param file_path: 临时文件路径
    :type file_path: Path
    :return: 知识导入任务字节串
    :rtype: bytes
    """
    return json.dumps(
        {
            "task_id": "task-1",
            "file_path": str(file_path),
            "file_name": "knowledge.txt",
            "uploader": "tester",
            "knowledge_base_id": "base-1",
            "business_module": "售后",
        }
    ).encode()


def test_business_consumers_use_unique_logical_queues_and_legacy_module_is_removed() -> None:
    """
    验证三个逻辑队列唯一且旧 utils.consumer 不再提供订阅注册入口
    :return: None
    :rtype: None
    """
    consumers = [
        AgentTaskConsumer(),
        ConversationPersistenceConsumer(),
        KnowledgeImportConsumer(),
    ]

    assert {consumer.queue_name for consumer in consumers} == {
        AGENT_TASK_QUEUE,
        CONVERSATION_PERSIST_QUEUE,
        KNOWLEDGE_IMPORT_QUEUE,
    }
    assert len({consumer.queue_name for consumer in consumers}) == len(consumers)
    assert importlib.util.find_spec("utils.consumer") is None


@pytest.mark.parametrize("raw_message", [b"\xff", b""])
async def test_agent_task_invalid_protobuf_or_contract_is_dropped(
    raw_message: bytes,
) -> None:
    """
    验证无法解析或缺少业务字段的 Agent 任务被丢弃
    :param raw_message: 无效 Agent 任务字节
    :type raw_message: bytes
    :return: None
    :rtype: None
    """
    result = await AgentTaskConsumer().consume(raw_message)

    assert result is ConsumerResult.DROP


async def test_agent_task_completes_conversation_and_invokes_webhook() -> None:
    """
    验证 Agent 任务注入 request-id、调用 Agent、补全会话、提交事务并回调 webhook
    :return: None
    :rtype: None
    """
    current_pair: Dict[str, Any] = {
        "question_seq_id": 2,
        "question": "退款规则是什么？",
        "answer": "",
    }
    conversation = SimpleNamespace(
        messages_json=[
            {
                "question_seq_id": 1,
                "answer_seq_id": 1,
                "question": "历史",
                "answer": "历史回答",
            },
            current_pair,
        ]
    )
    database_context = AsyncSessionContext()
    redis_client = MagicMock()
    redis_client.get_seq_id = AsyncMock(return_value=3)

    with (
        patch(
            "consumer.agent_task_consumer.AsyncSessionLocal",
            return_value=database_context,
        ),
        patch(
            "consumer.agent_task_consumer._get_conversation",
            new=AsyncMock(return_value=conversation),
        ),
        patch(
            "consumer.agent_task_consumer.call_agent",
            new=AsyncMock(return_value="支持七天退款"),
        ) as call_agent,
        patch(
            "consumer.agent_task_consumer.get_redis_client",
            new=AsyncMock(return_value=redis_client),
        ),
        patch("consumer.agent_task_consumer._now_ms", side_effect=[1000, 1040]),
        patch("consumer.agent_task_consumer.set_request_id") as set_request_id,
        patch("consumer.agent_task_consumer.invoke_callback", new=AsyncMock()) as invoke_callback,
    ):
        result = await AgentTaskConsumer().consume(build_agent_task())

    assert result is ConsumerResult.SUCCESS
    set_request_id.assert_called_once_with("request-1")
    call_agent.assert_awaited_once_with(
        "customer_service",
        "session-1",
        7,
        [conversation.messages_json[0]],
        "退款规则是什么？",
    )
    redis_client.get_seq_id.assert_awaited_once_with("session-1", 1)
    database_context.session.commit.assert_awaited_once_with()
    assert current_pair == {
        "question_seq_id": 2,
        "question": "退款规则是什么？",
        "answer": "支持七天退款",
        "answer_seq_id": 3,
        "answer_at": 1040,
        "duration_ms": 40,
    }
    invoke_callback.assert_awaited_once_with("https://example.com/callback", "session-1", current_pair)


async def test_agent_task_database_failure_is_retried() -> None:
    """
    验证 Agent 任务遇到数据库基础设施异常时返回重试
    :return: None
    :rtype: None
    """
    database_context = AsyncSessionContext()

    with (
        patch(
            "consumer.agent_task_consumer.AsyncSessionLocal",
            return_value=database_context,
        ),
        patch(
            "consumer.agent_task_consumer._get_conversation",
            new=AsyncMock(side_effect=ConnectionError("database unavailable")),
        ),
    ):
        result = await AgentTaskConsumer().consume(build_agent_task())

    assert result is ConsumerResult.RETRY


@pytest.mark.parametrize(
    "payload",
    [
        b"not-json",
        json.dumps([]).encode(),
        json.dumps({"session_id": "session-1", "user_id": 7}).encode(),
        json.dumps({"session_id": "session-1", "user_id": True, "pair": {}}).encode(),
    ],
)
async def test_conversation_persistence_invalid_message_is_dropped(
    payload: bytes,
) -> None:
    """
    验证无效对话持久化消息被丢弃且不进入数据库处理
    :param payload: 无效 JSON 消息
    :type payload: bytes
    :return: None
    :rtype: None
    """
    result = await ConversationPersistenceConsumer().consume(payload)

    assert result is ConsumerResult.DROP


async def test_conversation_persistence_appends_with_row_lock_and_commits() -> None:
    """
    验证持久化消费者调用行锁追加并在成功后提交事务
    :return: None
    :rtype: None
    """
    database_context = AsyncSessionContext()
    repository = MagicMock()
    repository.append_message = AsyncMock()
    payload = {
        "session_id": "session-1",
        "user_id": 7,
        "pair": {"question": "q", "answer": "a"},
    }

    with (
        patch(
            "consumer.conversation_persistence_consumer.AsyncSessionLocal",
            return_value=database_context,
        ),
        patch(
            "consumer.conversation_persistence_consumer.ConversationRepository",
            return_value=repository,
        ),
    ):
        result = await ConversationPersistenceConsumer().consume(json.dumps(payload).encode())

    assert result is ConsumerResult.SUCCESS
    repository.append_message.assert_awaited_once_with("session-1", 7, payload["pair"])
    database_context.session.commit.assert_awaited_once_with()


async def test_conversation_persistence_database_failure_is_retried_without_commit() -> None:
    """
    验证持久化数据库失败返回重试且不会提交事务
    :return: None
    :rtype: None
    """
    database_context = AsyncSessionContext()
    repository = MagicMock()
    repository.append_message = AsyncMock(side_effect=ConnectionError("database unavailable"))
    payload = {"session_id": "session-1", "user_id": 7, "pair": {"question": "q"}}

    with (
        patch(
            "consumer.conversation_persistence_consumer.AsyncSessionLocal",
            return_value=database_context,
        ),
        patch(
            "consumer.conversation_persistence_consumer.ConversationRepository",
            return_value=repository,
        ),
    ):
        result = await ConversationPersistenceConsumer().consume(json.dumps(payload).encode())

    assert result is ConsumerResult.RETRY
    database_context.session.commit.assert_not_awaited()


async def test_knowledge_import_success_logs_result_and_removes_temporary_file(
    tmp_path: Path,
) -> None:
    """
    验证知识导入成功后记录结果并清理临时文件
    :param tmp_path: pytest 临时目录
    :type tmp_path: Path
    :return: None
    :rtype: None
    """
    temporary_file = tmp_path / "knowledge.txt"
    temporary_file.write_text("knowledge", encoding="utf-8")
    import_result = SimpleNamespace(total=2, success=1, skipped=1, errors=["重复内容"])

    with patch(
        "consumer.knowledge_import_consumer.execute_import",
        new=AsyncMock(return_value=import_result),
    ) as execute_import:
        result = await KnowledgeImportConsumer().consume(build_knowledge_task(temporary_file))

    assert result is ConsumerResult.SUCCESS
    execute_import.assert_awaited_once_with(
        file_path=str(temporary_file),
        file_name="knowledge.txt",
        uploader="tester",
        knowledge_base_id="base-1",
        business_module="售后",
    )
    assert not temporary_file.exists()


async def test_knowledge_import_failure_is_dropped_after_cleanup(
    tmp_path: Path,
) -> None:
    """
    验证 execute_import 失败保持清理并终止当前消息的原行为
    :param tmp_path: pytest 临时目录
    :type tmp_path: Path
    :return: None
    :rtype: None
    """
    temporary_file = tmp_path / "knowledge.txt"
    temporary_file.write_text("knowledge", encoding="utf-8")

    with patch(
        "consumer.knowledge_import_consumer.execute_import",
        new=AsyncMock(side_effect=RuntimeError("import failed")),
    ):
        result = await KnowledgeImportConsumer().consume(build_knowledge_task(temporary_file))

    assert result is ConsumerResult.DROP
    assert not temporary_file.exists()


async def test_knowledge_import_cancellation_propagates_after_cleanup(
    tmp_path: Path,
) -> None:
    """
    验证知识导入取消异常不会被吞掉且 finally 仍清理临时文件
    :param tmp_path: pytest 临时目录
    :type tmp_path: Path
    :return: None
    :rtype: None
    """
    temporary_file = tmp_path / "knowledge.txt"
    temporary_file.write_text("knowledge", encoding="utf-8")

    with (
        patch(
            "consumer.knowledge_import_consumer.execute_import",
            new=AsyncMock(side_effect=asyncio.CancelledError()),
        ),
        pytest.raises(asyncio.CancelledError),
    ):
        await KnowledgeImportConsumer().consume(build_knowledge_task(temporary_file))

    assert not temporary_file.exists()


async def test_knowledge_import_cleanup_failure_does_not_retry_successful_import(
    tmp_path: Path,
) -> None:
    """
    验证导入成功后的临时文件清理失败保持只记录日志并确认消息
    :param tmp_path: pytest 临时目录
    :type tmp_path: Path
    :return: None
    :rtype: None
    """
    temporary_file = tmp_path / "knowledge.txt"
    temporary_file.write_text("knowledge", encoding="utf-8")
    import_result = SimpleNamespace(total=1, success=1, skipped=0, errors=[])

    with (
        patch(
            "consumer.knowledge_import_consumer.execute_import",
            new=AsyncMock(return_value=import_result),
        ),
        patch(
            "consumer.knowledge_import_consumer.os.remove",
            side_effect=OSError("permission denied"),
        ),
    ):
        result = await KnowledgeImportConsumer().consume(build_knowledge_task(temporary_file))

    assert result is ConsumerResult.SUCCESS
    assert temporary_file.exists()
