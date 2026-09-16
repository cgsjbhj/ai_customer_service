#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_image_merge.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 图片两段合并 stage 单元测试 (ImageMergeStage)

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.webhook import WebhookRequest
from app.services.webhook_pipeline import ImageMergeStage, StageResult, WebhookContext


def _make_request(**overrides) -> WebhookRequest:
    defaults = {
        "robotKey": "test-key",
        "conversationId": "conv-1",
        "content": "",
        "contentType": 1,
        "isGroupChat": False,
        "type": "chat.message",
        "pic": "",
        "messageId": "msg-001",
        "senderName": "张三",
    }
    defaults.update(overrides)
    return WebhookRequest(**defaults)


def _make_context(request: WebhookRequest) -> WebhookContext:
    return WebhookContext(
        config_entry={},
        agent_id="customer_service",
        send_source=1,
        robot_key="test-key",
        session_id="session-1",
        user_id=0,
        sender_name="张三",
        request=request,
    )


class TestImageMergeStage:
    """图片两段缓存合并 stage。"""

    @pytest.mark.asyncio
    async def test_phase1_cache_content(self) -> None:
        """第一阶段 chat.message + contentType=7 带 pic URL 应缓存 content 并短路（不发布占位任务）。"""
        with patch("app.services.webhook_pipeline.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            stage = ImageMergeStage()
            req = _make_request(pic="https://img.example.com/pic.jpg", content="你好", contentType=7)
            ctx = _make_context(req)

            result = await stage.process(ctx)
            assert result is StageResult.SHORT_CIRCUIT
            assert ctx.request.content == "你好"
            assert mock_client.set.called

    @pytest.mark.asyncio
    async def test_phase1_placeholder_no_pic_cached_and_short_circuits(self) -> None:
        """第一阶段占位 (chat.message + contentType=7 且 pic 空) 也应缓存并短路, 不再被误发布。"""
        with patch("app.services.webhook_pipeline.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            stage = ImageMergeStage()
            req = _make_request(pic="", content="图片描述占位", contentType=7)
            ctx = _make_context(req)

            result = await stage.process(ctx)
            assert result is StageResult.SHORT_CIRCUIT
            assert mock_client.set.called
            cached_payload = mock_client.set.call_args[0][1]
            assert json.loads(cached_payload)["content"] == "图片描述占位"

    @pytest.mark.asyncio
    async def test_phase2_image_arrives_merges(self) -> None:
        """第二阶段 message.image 到达应合并。"""
        with patch("app.services.webhook_pipeline.get_redis_client") as mock_redis:
            cached_data = json.dumps({"content": "你好", "senderName": "张三"})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached_data
            mock_redis.return_value = mock_client

            stage = ImageMergeStage()
            req = _make_request(
                type="message.image",
                pic="https://img.example.com/pic.jpg",
                messageId="msg-001",
            )
            ctx = _make_context(req)

            result = await stage.process(ctx)
            assert result is StageResult.CONTINUE
            assert ctx.request.content == "你好"
            assert ctx.request.contentType == 7

    @pytest.mark.asyncio
    async def test_phase2_no_cache_short_circuits(self) -> None:
        """第二阶段无缓存应短路。"""
        with patch("app.services.webhook_pipeline.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            stage = ImageMergeStage()
            req = _make_request(type="message.image", pic="https://img.example.com/pic.jpg")
            ctx = _make_context(req)

            result = await stage.process(ctx)
            assert result is StageResult.SHORT_CIRCUIT

    @pytest.mark.asyncio
    async def test_plain_text_passes_through(self) -> None:
        """纯文本消息不触发合并直接通过。"""
        with patch("app.services.webhook_pipeline.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_redis.return_value = mock_client

            stage = ImageMergeStage()
            req = _make_request(content="你好", contentType=1)
            ctx = _make_context(req)

            result = await stage.process(ctx)
            assert result is StageResult.CONTINUE
            assert ctx.request.content == "你好"
