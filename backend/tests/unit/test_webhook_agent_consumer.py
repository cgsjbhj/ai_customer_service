#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者逻辑单元测试
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from consumer.webhook_agent_consumer import WebhookAgentConsumer, _write_conversation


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
    """消费处理流程。"""

    @pytest.mark.asyncio
    async def test_process_text_message(self) -> None:
        """文本消息处理应调用 call_agent 并回写 PG。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
        ):
                        mock_call.return_value = "AI 回复"
                        mock_cfg.resolve.return_value = {
                            "agent_id": "cs",
                            "send_source": 1,
                            "access_key": "ak",
                            "access_secret": "as",
                            "api_base_url": "https://yjy.example.com",
                        }
                        mock_adapter = AsyncMock()
                        mock_adapter.send_message.return_value = True
                        mock_adapter_cls.return_value = mock_adapter
                        mock_write_coro = AsyncMock()
                        mock_write.return_value = mock_write_coro

                        consumer = WebhookAgentConsumer()
                        task: Dict[str, Any] = {
                            "session_id": "s1",
                            "agent_id": "cs",
                            "robot_key": "rk1",
                            "send_source": 1,
                            "conversation_id": "conv-1",
                            "content": "hello",
                            "user_id": 1,
                            "sender_name": "张三",
                            "msg_type": 1,
                        }
                        await consumer.process_message(task)

                        mock_call.assert_called_once()
                        mock_adapter.send_message.assert_called_once()


class TestWriteConversation:
    """PG 会话写入。"""

    @pytest.mark.asyncio
    async def test_new_conversation_created(self) -> None:
        """新会话应自动创建。"""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_result

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复")

        assert mock_db.add.called
        assert mock_db.commit.called
        # 验证 user_id=0 哨兵值
        args, _ = mock_db.add.call_args
        conv = args[0]
        assert conv.user_id == 0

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

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复")

        assert len(mock_conv.messages_json) == 1
        assert mock_db.commit.called
