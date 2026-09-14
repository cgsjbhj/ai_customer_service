#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者逻辑单元测试 (回声丢弃 + robotKey 前置 + 换序 + 异常收敛)
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from consumer.base_consumer import ConsumerResult
from consumer.webhook_agent_consumer import WebhookAgentConsumer, _write_conversation

_VALID_CONFIG: Dict[str, Any] = {
    "agent_id": "cs",
    "send_source": 1,
    "access_key": "ak",
    "access_secret": "as",
    "api_base_url": "https://yjy.example.com",
}


def _build_task(message_id: str = "ww20260908-0001") -> Dict[str, Any]:
    """构造一条标准 webhook 任务字典"""
    return {
        "session_id": "s1",
        "agent_id": "cs",
        "robot_key": "rk1",
        "send_source": 1,
        "conversation_id": "R:10742606173158961",
        "content": "hello",
        "user_id": 10742606173158961,
        "sender_name": "张三",
        "msg_type": 1,
        "message_id": message_id,
    }


class TestUnpackMessage:
    """JSON 消息解包。"""

    def test_unpack_valid_json(self) -> None:
        """有效 JSON 应正确解包。"""
        consumer = WebhookAgentConsumer()
        raw = b'{"session_id":"s1","agent_id":"cs","content":"hello"}'
        result = consumer.unpack_message(raw)
        assert result["session_id"] == "s1"
        assert result["agent_id"] == "cs"
        assert result["content"] == "hello"


class TestProcessMessage:
    """消费处理流程: robotKey 前置 → call_agent → 落库 → 回发。"""

    @pytest.mark.asyncio
    async def test_process_text_message(self) -> None:
        """文本消息处理应按 call_agent → 落库 → 回发顺序执行。"""
        call_order: list = []

        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            mock_call.return_value = "AI 回复"
            mock_call.side_effect = lambda *a, **k: call_order.append("call_agent") or "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = True
            mock_adapter.send_message.side_effect = lambda *a, **k: call_order.append("send_message") or True
            mock_adapter_cls.return_value = mock_adapter
            mock_write.return_value = None
            mock_write.side_effect = lambda *a, **k: call_order.append("write_conversation")

            consumer = WebhookAgentConsumer()
            await consumer.process_message(_build_task())

            mock_call.assert_called_once()
            mock_adapter.send_message.assert_called_once()
            mock_write.assert_called_once()
            # 换序断言: 落库必须先于回发 (不可撤回的外部推送最后发生)
            assert call_order == ["call_agent", "write_conversation", "send_message"]

    @pytest.mark.asyncio
    async def test_echo_task_dropped_silently(self) -> None:
        """gm- 前缀回声任务: 直接完成, 不调 LLM/不落库/不回发 (清存量回声)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            consumer = WebhookAgentConsumer()
            task = _build_task(message_id="gm-6f1c2d3e-0001")
            result = await consumer.consume(__import__("json").dumps(task).encode())

            assert result is ConsumerResult.SUCCESS
            mock_call.assert_not_called()
            mock_write.assert_not_called()
            mock_adapter_cls.assert_not_called()
            mock_cfg.resolve.assert_not_called()

    @pytest.mark.asyncio
    async def test_robot_key_resolve_failfast_before_llm(self) -> None:
        """robotKey 配置缺失: 前置 fail-fast DROP, 不调 LLM/不落库 (评审 S1)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            mock_cfg.resolve.return_value = None
            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.DROP
            mock_call.assert_not_called()
            mock_write.assert_not_called()

    @pytest.mark.asyncio
    async def test_write_failure_aborts_before_send(self) -> None:
        """落库异常: 不回发、按永久失败 DROP (推送副作用未发生)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.side_effect = RuntimeError("db down")
            mock_adapter_cls.return_value = AsyncMock()

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.DROP
            mock_call.assert_called_once()
            mock_write.assert_called_once()
            mock_adapter_cls.return_value.send_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_httpx_exception_is_permanent(self) -> None:
        """回发 httpx 网络异常: 收敛为永久失败 DROP (全路径零 RETRY)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.side_effect = RuntimeError("httpx connect timeout")
            mock_adapter_cls.return_value = mock_adapter

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.DROP
            mock_write.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_business_failure_keeps_persisted_record(self) -> None:
        """回发业务失败 (HTTP 通、业务码失败): 终态 SUCCESS, 已落库记录保留不重试 (评审 S2)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = False
            mock_adapter_cls.return_value = mock_adapter

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.SUCCESS
            mock_write.assert_called_once()
            mock_adapter.send_message.assert_called_once()


class TestWriteConversation:
    """PG 会话写入。"""

    @pytest.mark.asyncio
    async def test_new_conversation_created(self) -> None:
        """新会话应自动创建, user_id 落库外部会话 ID 原值。"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_result

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复", "yjy_wework", "R:10742606173158961")

        assert mock_db.add.called
        assert mock_db.commit.called
        # 验证落库 client 与 user_id (=conversation_id 原值, 不使用载荷 senderId)
        args, _ = mock_db.add.call_args
        conv = args[0]
        assert conv.user_id == "R:10742606173158961"
        assert conv.client == "yjy_wework"

    @pytest.mark.asyncio
    async def test_existing_conversation_updated(self) -> None:
        """已有会话应追加消息。"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_conv = MagicMock()
        mock_conv.messages_json = []
        mock_conv.title = "旧标题"
        mock_result.scalar_one_or_none.return_value = mock_conv
        mock_db.execute.return_value = mock_result

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复", "yjy_wework", "R:10742606173158961")

        assert len(mock_conv.messages_json) == 1
        assert mock_db.commit.called
