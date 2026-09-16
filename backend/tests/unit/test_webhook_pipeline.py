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

        req = SendMessageRequest(robotKey="test-key", conversationId="conv-1", content="你好", type="chat.message")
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


class TestEchoRejection:
    """webhook 入口回声拒收 (gm- 前缀短路, 返回 200 空 pair)。"""

    @pytest.mark.asyncio
    async def test_echo_message_short_circuits_before_pipeline(self) -> None:
        """gm- 前缀回声: 责任链不执行, 返回成功空消息对, 不产生新任务"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="机器人自己的回复",
            messageId="gm-6f1c2d3e-0001",
        )
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_not_awaited()
        assert result.data.question == ""
        assert result.data.answer == ""

    @pytest.mark.asyncio
    async def test_platform_message_enters_pipeline(self) -> None:
        """平台原生格式 (ww 前缀): 正常进入责任链, 不被回声拒收拦截"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest
        from app.services.webhook_pipeline import StageResult

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="用户提问",
            messageId="ww20260908-0001",
            type="chat.message",
        )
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
                new=AsyncMock(return_value=StageResult.CONTINUE),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_awaited_once()
        assert result.data.question == "用户提问"


class TestEventTypeWhitelist:
    """webhook 事件类型白名单准入 (robot.login 等非消息事件礼貌拒收, 200 空 pair)。"""

    @pytest.mark.asyncio
    async def test_robot_login_event_rejected_before_session_mapping(self) -> None:
        """robot.login 事件 (无 conversationId): 不建会话映射不进责任链, 返回 200 空 pair"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId=None,
            type="robot.login",
            messageId="ww20260916-0001",
        )
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.WebhookService,
                "resolve_session",
                new=AsyncMock(),
            ) as mocked_resolve,
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        # 拒收必须发生在会话映射之前: 不为无会话事件创建 webhook:session:None 脏映射
        mocked_resolve.assert_not_awaited()
        mocked_run.assert_not_awaited()
        assert result.data.question == ""
        assert result.data.answer == ""

    @pytest.mark.asyncio
    async def test_message_image_rejected(self) -> None:
        """message.image 暂不在白名单 (图片链路停用): 拒收不进责任链"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            type="message.image",
            messageId="ww20260916-0002",
            pic="https://img.example.com/pic.jpg",
        )
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_not_awaited()
        assert result.data.question == ""

    @pytest.mark.asyncio
    async def test_chat_message_enters_chain(self) -> None:
        """chat.message 命中白名单: 正常进入会话映射与责任链"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest
        from app.services.webhook_pipeline import StageResult

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="白名单内消息",
            type="chat.message",
            messageId="ww20260916-0003",
        )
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
            ) as mocked_resolve,
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(return_value=StageResult.CONTINUE),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_resolve.assert_awaited_once()
        mocked_run.assert_awaited_once()
        assert result.data.question == "白名单内消息"


class TestContentTypeWhitelist:
    """webhook 消息形态白名单准入 (contentType=1011 系统通知拒收, 200 空 pair)。"""

    @pytest.mark.asyncio
    async def test_system_notice_rejected_before_session_mapping(self) -> None:
        """进群系统通知 (chat.message + contentType=1011): 拒收, 不建会话映射不进责任链 (生产日志 2017 行实例)"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="R:1970324953037271",
            content="接单助理14加入了群聊",
            type="chat.message",
            contentType=1011,
            messageId="ww2026091609082300001005",
            isGroupChat=True,
        )
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.WebhookService,
                "resolve_session",
                new=AsyncMock(),
            ) as mocked_resolve,
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_resolve.assert_not_awaited()
        mocked_run.assert_not_awaited()
        assert result.data.question == ""
        assert result.data.answer == ""

    @pytest.mark.asyncio
    async def test_unknown_content_type_rejected(self) -> None:
        """未知 contentType (999): 默认拒收不进责任链, warning 可作为扩白观察窗口"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="未知形态消息",
            type="chat.message",
            contentType=999,
            messageId="ww20260916-0004",
        )
        mock_request = MagicMock()
        mock_request.client = None

        with (
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_not_awaited()
        assert result.data.question == ""

    @pytest.mark.asyncio
    async def test_text_message_enters_chain(self) -> None:
        """contentType=1 普通文本: 正常进入会话映射与责任链"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest
        from app.services.webhook_pipeline import StageResult

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="用户提问",
            type="chat.message",
            contentType=1,
            messageId="ww20260916-0005",
        )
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
            ) as mocked_resolve,
            patch.object(
                conv_mod.WebhookPipeline,
                "run",
                new=AsyncMock(return_value=StageResult.CONTINUE),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_resolve.assert_awaited_once()
        mocked_run.assert_awaited_once()
        assert result.data.question == "用户提问"

    @pytest.mark.asyncio
    async def test_image_placeholder_enters_chain(self) -> None:
        """contentType=7 图片占位: 入口放行 (缓存短路由 ImageMergeStage 负责, 图片链路恢复依赖此放行)"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest
        from app.services.webhook_pipeline import StageResult

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="图片描述占位",
            type="chat.message",
            contentType=7,
            messageId="ww20260916-0006",
        )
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
                new=AsyncMock(return_value=StageResult.CONTINUE),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_awaited_once()
        assert result.data.question == "图片描述占位"

    @pytest.mark.asyncio
    async def test_missing_content_type_defaults_to_text(self) -> None:
        """contentType 缺省 (None): 兜底按 1 处理放行, 与 WebhookRequest 构造默认一致"""
        from app.api.endpoints import conversations as conv_mod
        from app.schemas.conversation import SendMessageRequest
        from app.services.webhook_pipeline import StageResult

        req = SendMessageRequest(
            robotKey="test-key",
            conversationId="conv-1",
            content="缺省形态消息",
            type="chat.message",
            messageId="ww20260916-0007",
        )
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
                new=AsyncMock(return_value=StageResult.CONTINUE),
            ) as mocked_run,
        ):
            result = await conv_mod._send_message_webhook(req, mock_request, AsyncMock())

        mocked_run.assert_awaited_once()
        assert result.data.question == "缺省形态消息"


class TestSendMessageRequestIdCoercion:
    """SendMessageRequest ID 类字段的 int→str 归一化 (审查 W2)。"""

    def test_int_message_id_coerced_to_str(self) -> None:
        """messageId 以 int 上送: 归一化为 str, 不触发 422 (避免平台重推循环)"""
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(robotKey="rk", messageId=17573472000005)
        assert req.messageId == "17573472000005"

    def test_int_conversation_id_and_sender_id_coerced(self) -> None:
        """conversationId/senderId 以 int 上送: 同样归一化为 str"""
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(
            robotKey="rk",
            conversationId=10742606173158961,
            senderId=98765432101234567,
        )
        assert req.conversationId == "10742606173158961"
        assert req.senderId == "98765432101234567"

    def test_str_ids_unchanged(self) -> None:
        """字符串 ID 原样保留, 不受归一化影响"""
        from app.schemas.conversation import SendMessageRequest

        req = SendMessageRequest(robotKey="rk", messageId="ww2026-0001", senderId="u-1")
        assert req.messageId == "ww2026-0001"
        assert req.senderId == "u-1"
