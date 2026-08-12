#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_image_merge.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 图片两段合并单元测试
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.webhook import WebhookRequest
from app.services.webhook_service import WebhookService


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


class TestImageMerge:
    """图片两段缓存合并。"""

    @pytest.mark.asyncio
    async def test_phase1_cache_content(self) -> None:
        """第一阶段 chat.message 带 pic URL 应缓存 content。"""
        with patch("app.services.webhook_service.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            svc = WebhookService(AsyncMock())
            req = _make_request(pic="https://img.example.com/pic.jpg", content="你好")

            result = await svc.handle_image_merge(req)
            assert result is not None
            assert result.content == "你好"
            assert mock_client.set.called

    @pytest.mark.asyncio
    async def test_phase2_image_arrives_merges(self) -> None:
        """第二阶段 message.image 到达应合并。"""
        with patch("app.services.webhook_service.get_redis_client") as mock_redis:
            cached_data = json.dumps({"content": "你好", "senderName": "张三"})
            mock_client = AsyncMock()
            mock_client.get.return_value = cached_data
            mock_redis.return_value = mock_client

            svc = WebhookService(AsyncMock())
            req = _make_request(
                type="message.image",
                pic="https://img.example.com/pic.jpg",
                messageId="msg-001",
            )

            result = await svc.handle_image_merge(req)
            assert result is not None
            assert result.content == "你好"
            assert result.contentType == 7

    @pytest.mark.asyncio
    async def test_phase2_no_cache_returns_none(self) -> None:
        """第二阶段无缓存应返回 None。"""
        with patch("app.services.webhook_service.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_client.get.return_value = None
            mock_redis.return_value = mock_client

            svc = WebhookService(AsyncMock())
            req = _make_request(type="message.image", pic="https://img.example.com/pic.jpg")

            result = await svc.handle_image_merge(req)
            assert result is None

    @pytest.mark.asyncio
    async def test_plain_text_passes_through(self) -> None:
        """纯文本消息不触发合并直接通过。"""
        with patch("app.services.webhook_service.get_redis_client") as mock_redis:
            mock_client = AsyncMock()
            mock_redis.return_value = mock_client

            svc = WebhookService(AsyncMock())
            req = _make_request(content="你好", contentType=1)

            result = await svc.handle_image_merge(req)
            assert result is not None
            assert result.content == "你好"
