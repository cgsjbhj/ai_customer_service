#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_pipeline.py
# @Author: 金松
# @Date: 2026/8/14
# @Desc: WebhookPipeline 责任链单元测试 — run 循环与 endpoint DEFERRED 占位分流

from typing import List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.webhook import WebhookRequest
from app.services.webhook_pipeline import (
    StageResult,
    WebhookContext,
    WebhookPipeline,
    WebhookStage,
)


class _OrderedStage(WebhookStage):
    """按调用顺序记录 label 的测试 stage。"""

    def __init__(self, label: str, result: StageResult, order: List[str]) -> None:
        self._label = label
        self._result = result
        self._order = order

    async def process(self, ctx: WebhookContext) -> StageResult:
        self._order.append(self._label)
        return self._result


def _make_context() -> WebhookContext:
    return WebhookContext(
        config_entry={},
        agent_id="customer_service",
        send_source=1,
        robot_key="test-key",
        session_id="session-1",
        user_id=0,
        sender_name="张三",
        request=WebhookRequest(robotKey="test-key", conversationId="conv-1"),
    )


class TestWebhookPipelineRun:
    """run 循环的透传/短路/挂起/顺序语义。"""

    @pytest.mark.asyncio
    async def test_continue_passthrough(self) -> None:
        """全部 CONTINUE 时返回 CONTINUE, 所有 stage 均执行。"""
        order: List[str] = []
        pipeline = WebhookPipeline(
            [
                _OrderedStage("a", StageResult.CONTINUE, order),
                _OrderedStage("b", StageResult.CONTINUE, order),
            ]
        )
        result = await pipeline.run(_make_context())
        assert result is StageResult.CONTINUE
        assert order == ["a", "b"]

    @pytest.mark.asyncio
    async def test_short_circuit_stops_chain(self) -> None:
        """SHORT_CIRCUIT 短路, 后续 stage 不执行。"""
        order: List[str] = []
        pipeline = WebhookPipeline(
            [
                _OrderedStage("a", StageResult.SHORT_CIRCUIT, order),
                _OrderedStage("b", StageResult.CONTINUE, order),
            ]
        )
        result = await pipeline.run(_make_context())
        assert result is StageResult.SHORT_CIRCUIT
        assert order == ["a"]

    @pytest.mark.asyncio
    async def test_deferred_returned(self) -> None:
        """DEFERRED 原样返回, 后续 stage 不执行。"""
        order: List[str] = []
        pipeline = WebhookPipeline(
            [
                _OrderedStage("a", StageResult.CONTINUE, order),
                _OrderedStage("b", StageResult.DEFERRED, order),
                _OrderedStage("c", StageResult.CONTINUE, order),
            ]
        )
        result = await pipeline.run(_make_context())
        assert result is StageResult.DEFERRED
        assert order == ["a", "b"]

    @pytest.mark.asyncio
    async def test_stage_order(self) -> None:
        """stage 按声明顺序执行。"""
        order: List[str] = []
        pipeline = WebhookPipeline(
            [
                _OrderedStage("first", StageResult.CONTINUE, order),
                _OrderedStage("second", StageResult.CONTINUE, order),
                _OrderedStage("third", StageResult.CONTINUE, order),
            ]
        )
        await pipeline.run(_make_context())
        assert order == ["first", "second", "third"]


class TestEndpointDeferred:
    """endpoint 对 DEFERRED 的占位分流 (Decision 9)。"""

    @pytest.mark.asyncio
    async def test_deferred_returns_placeholder(self) -> None:
        """pipeline 返回 DEFERRED 时 endpoint 返回占位空消息对。"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(robotKey="test-key", conversationId="conv-1", content="你好")
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.webhook_config,
                "resolve",
                return_value={"agent_id": "cs", "send_source": 1},
            ),
            patch.object(
                conv_mod.WebhookService,
                "resolve_session",
                new=AsyncMock(return_value="session-1"),
            ),
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(return_value=StageResult.DEFERRED),
            ),
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        assert result.data.question == ""
        assert result.data.question_seq_id == 0
