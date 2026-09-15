#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者逻辑单元测试 (回声丢弃 + robotKey 前置 + 换序 + 异常收敛)
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from consumer.base_consumer import ConsumerResult
from consumer.webhook_agent_consumer import WebhookAgentConsumer, _load_history, _write_conversation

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


def _wired_db(flush_side_effect: Optional[Exception] = None) -> AsyncMock:
    """
    构造 begin_nested 正确接线的 AsyncSession mock

    AsyncMock 的属性自动生成物不支持 `async with` (返回 coroutine 而非 async CM),
    需显式接线 begin_nested → MagicMock 返回异步上下文管理器; flush 可注入异常。
    """
    db = AsyncMock()
    nested_cm = AsyncMock()
    nested_cm.__aenter__ = AsyncMock(return_value=None)
    nested_cm.__aexit__ = AsyncMock(return_value=False)
    db.begin_nested = MagicMock(return_value=nested_cm)
    if flush_side_effect is not None:
        db.flush = AsyncMock(side_effect=flush_side_effect)
    return db


def _select_result(conv: Any) -> MagicMock:
    """构造 scalar_one_or_none 返回指定会话的查询结果"""
    result = MagicMock()
    result.scalar_one_or_none.return_value = conv
    return result


def _session_ctx(db: AsyncMock) -> MagicMock:
    """构造 AsyncSessionLocal 调用返回的异步上下文管理器 mock"""
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=db)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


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
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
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
            mock_svc_cls.return_value = AsyncMock()

            consumer = WebhookAgentConsumer()
            await consumer.process_message(_build_task())

            mock_call.assert_called_once()
            mock_adapter.send_message.assert_called_once()
            mock_write.assert_called_once()
            # 换序断言: 落库必须先于回发 (不可撤回的外部推送最后发生)
            assert call_order == ["call_agent", "write_conversation", "send_message"]

    @pytest.mark.asyncio
    async def test_call_agent_receives_loaded_history(self) -> None:
        """call_agent 收到 _load_history 的结果作为上下文参数 (同会话连续性)。"""
        history = [{"question": "红冲是什么?", "answer": "红冲指退回金额的操作"}]
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=history)) as mock_load,
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation"),
            patch("consumer.webhook_agent_consumer.WebhookService"),
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_adapter_cls.return_value = AsyncMock()

            consumer = WebhookAgentConsumer()
            await consumer.process_message(_build_task())

            mock_load.assert_awaited_once_with("s1")
            assert mock_call.call_args[0][3] == history

    @pytest.mark.asyncio
    async def test_echo_task_dropped_silently(self) -> None:
        """gm- 前缀回声任务: 直接完成, 不调 LLM/不落库/不回发 (清存量回声)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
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
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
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
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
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
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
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
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = False
            mock_adapter_cls.return_value = mock_adapter
            mock_svc_cls.return_value = AsyncMock()

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.SUCCESS
            mock_write.assert_called_once()
            mock_adapter.send_message.assert_called_once()


class TestReplyRefresh:
    """回复回发完成后的会话映射 TTL 刷新 (仅续期; 异常不改变消费终态)。"""

    @pytest.mark.asyncio
    async def test_refresh_after_send_success(self) -> None:
        """回发成功: 以任务 conversation_id 调用刷新。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = True
            mock_adapter_cls.return_value = mock_adapter
            mock_svc = AsyncMock()
            mock_svc.refresh_session_ttl.return_value = True
            mock_svc_cls.return_value = mock_svc

            consumer = WebhookAgentConsumer()
            await consumer.process_message(_build_task())

            mock_svc.refresh_session_ttl.assert_awaited_once_with("R:10742606173158961")

    @pytest.mark.asyncio
    async def test_refresh_after_business_send_failure(self) -> None:
        """回发业务失败 (send_ok=False): 仍刷新 (回复已落库, 用户可能追问)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = False
            mock_adapter_cls.return_value = mock_adapter
            mock_svc = AsyncMock()
            mock_svc.refresh_session_ttl.return_value = False
            mock_svc_cls.return_value = mock_svc

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.SUCCESS
            mock_svc.refresh_session_ttl.assert_awaited_once_with("R:10742606173158961")

    @pytest.mark.asyncio
    async def test_refresh_exception_keeps_success_terminal(self) -> None:
        """刷新抛异常: 只记日志, 消费仍 SUCCESS 终态 (MUST NOT RETRY 重复落库)。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.return_value = True
            mock_adapter_cls.return_value = mock_adapter
            mock_svc = AsyncMock()
            mock_svc.refresh_session_ttl.side_effect = RuntimeError("redis down")
            mock_svc_cls.return_value = mock_svc

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.SUCCESS

    @pytest.mark.asyncio
    async def test_no_refresh_when_send_raises(self) -> None:
        """回发抛异常 (永久失败 DROP): 不走刷新。"""
        with (
            patch("consumer.webhook_agent_consumer.call_agent") as mock_call,
            patch("consumer.webhook_agent_consumer.webhook_config") as mock_cfg,
            patch("consumer.webhook_agent_consumer._load_history", new=AsyncMock(return_value=[])),
            patch("consumer.webhook_agent_consumer.YJYAdapter") as mock_adapter_cls,
            patch("consumer.webhook_agent_consumer._write_conversation") as mock_write,
            patch("consumer.webhook_agent_consumer.WebhookService") as mock_svc_cls,
        ):
            mock_call.return_value = "AI 回复"
            mock_cfg.resolve.return_value = _VALID_CONFIG
            mock_write.return_value = None
            mock_adapter = AsyncMock()
            mock_adapter.send_message.side_effect = RuntimeError("httpx connect timeout")
            mock_adapter_cls.return_value = mock_adapter
            mock_svc = AsyncMock()
            mock_svc_cls.return_value = mock_svc

            consumer = WebhookAgentConsumer()
            result = await consumer.consume(__import__("json").dumps(_build_task()).encode())

            assert result is ConsumerResult.DROP
            mock_svc.refresh_session_ttl.assert_not_awaited()


class TestWriteConversation:
    """PG 会话写入。"""

    @pytest.mark.asyncio
    async def test_new_conversation_created(self) -> None:
        """新会话应自动创建, user_id 落库外部会话 ID 原值。"""
        mock_db = _wired_db()
        mock_db.execute = AsyncMock(return_value=_select_result(None))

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
        mock_conv = MagicMock()
        mock_conv.messages_json = []
        mock_conv.title = "旧标题"
        mock_db = _wired_db()
        mock_db.execute = AsyncMock(return_value=_select_result(mock_conv))

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复", "yjy_wework", "R:10742606173158961")

        assert len(mock_conv.messages_json) == 1
        assert mock_db.commit.called


class TestLoadHistory:
    """LLM 上下文加载 (无锁读, 仅已回答问答对)。"""

    @pytest.mark.asyncio
    async def test_missing_conversation_returns_empty(self) -> None:
        """会话不存在: 返回空列表。"""
        db = AsyncMock()
        db.execute = AsyncMock(return_value=_select_result(None))
        with patch("consumer.webhook_agent_consumer.AsyncSessionLocal", return_value=_session_ctx(db)):
            history = await _load_history("s-none")

        assert history == []

    @pytest.mark.asyncio
    async def test_only_answered_pairs_mapped(self) -> None:
        """仅 answer 非空项构成上下文, 映射为 question/answer 字典。"""
        conv = MagicMock()
        conv.messages_json = [
            {"question": "q1", "answer": "a1"},
            {"question": "q2", "answer": ""},  # 未回答项过滤
            {"question": "q3", "answer": "a3"},
        ]
        db = AsyncMock()
        db.execute = AsyncMock(return_value=_select_result(conv))
        with patch("consumer.webhook_agent_consumer.AsyncSessionLocal", return_value=_session_ctx(db)):
            history = await _load_history("s1")

        assert history == [{"question": "q1", "answer": "a1"}, {"question": "q3", "answer": "a3"}]


class TestWriteConversationConcurrency:
    """并发写入安全 (评审整改: 行锁 + 唯一约束冲突兜底)。"""

    @pytest.mark.asyncio
    async def test_select_uses_row_lock(self) -> None:
        """会话查询应带 FOR UPDATE (串行化并发追加, 对齐 repositories 行锁写法)。"""
        mock_db = _wired_db()
        mock_db.execute = AsyncMock(return_value=_select_result(MagicMock(messages_json=[])))

        await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复", "yjy_wework", "R:10742606173158961")

        captured = mock_db.execute.call_args_list[0].args[0]
        assert "FOR UPDATE" in str(captured)

    @pytest.mark.asyncio
    async def test_concurrent_first_message_falls_back_to_append(self) -> None:
        """并发首条消息: INSERT 撞唯一约束后重查追加, 本条回复不丢弃。"""
        pair_a = {"question_seq_id": 1, "question": "第一条", "answer": "回复1"}
        winner_conv = MagicMock()
        winner_conv.messages_json = [pair_a]
        mock_db = _wired_db(flush_side_effect=IntegrityError("INSERT ...", {}, Exception("duplicate key")))
        mock_db.execute = AsyncMock(side_effect=[_select_result(None), _select_result(winner_conv)])

        await _write_conversation(mock_db, "s1", "cs", "第二条", "AI 回复2", "yjy_wework", "R:10742606173158961")

        # 首查 miss → savepoint 内 INSERT 冲突 → 重查命中先到方会话 → 追加不丢
        assert mock_db.execute.await_count == 2
        assert len(winner_conv.messages_json) == 2
        assert winner_conv.messages_json[1]["question"] == "第二条"
        assert winner_conv.messages_json[1]["question_seq_id"] == 2
        mock_db.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_integrity_error_without_row_recheck_raises(self) -> None:
        """冲突后重查仍无行 (真异常): 上抛 IntegrityError 不静默吞。"""
        mock_db = _wired_db(flush_side_effect=IntegrityError("INSERT ...", {}, Exception("duplicate key")))
        mock_db.execute = AsyncMock(side_effect=[_select_result(None), _select_result(None)])

        with pytest.raises(IntegrityError):
            await _write_conversation(mock_db, "s1", "cs", "你好", "AI 回复", "yjy_wework", "R:10742606173158961")
        mock_db.commit.assert_not_awaited()
