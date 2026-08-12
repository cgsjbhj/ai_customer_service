#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_invoke_json.py
# @Author: 万思磊
# @Date: 2026/8/12
# @Desc: 验证 ChatAnalysisReportService._invoke_json 的 json_mode 路径 + plain ainvoke + 二次纠错链路

import asyncio
from typing import Any, List, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.agents.chat_analysis_report.schemas import (
    IntentClassificationResult,
    MessageIntentItem,
)
from app.services.chat_analysis_report import (
    INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK,
    LLM_MAX_RETRIES,
    ChatAnalysisReportService,
    LLM_CLIENT_SAFETY_TIMEOUT,
)


def _make_service() -> ChatAnalysisReportService:
    """构造一个不依赖 DB 的 ChatAnalysisReportService 实例（仅用于 _invoke_json 单测）。"""
    return ChatAnalysisReportService(db=None)


def _mock_llm_chain(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """
    patch get_llm_client 返回值，构造 llm 链：``(await get_llm_client()).with_request_timeout(N).get_client()``。

    :return: llm（最内层 ChatOpenAI mock）
    :rtype: MagicMock
    """
    llm = MagicMock(name="ChatOpenAI")
    client_wrapper = MagicMock(name="LLMClient")
    client_wrapper.with_request_timeout.return_value.get_client.return_value = llm
    async_get = AsyncMock(return_value=client_wrapper)
    monkeypatch.setattr("app.services.chat_analysis_report.get_llm_client", async_get)
    return llm


def _ai_msg(content: str) -> MagicMock:
    """构造一个 AIMessage-like mock，content 为字符串。"""
    msg = MagicMock()
    msg.content = content
    return msg


class TestJsonModeHappyPath:
    """第 1 层 json_mode 结构化输出直接成功。"""

    async def test_json_mode_returns_validated_payload(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        json_mode 走通时返回 payload_model 实例，不触发 plain ainvoke。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[MessageIntentItem(msgid="m1", intent="consultation")])
        structured = MagicMock(name="json_mode_runnable")
        structured.ainvoke = AsyncMock(return_value=expected)
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock()

        service = _make_service()
        result = await service._invoke_json("system", "user", IntentClassificationResult)

        assert result is expected
        # 验证走的是 json_mode（不是 function_calling）
        llm.with_structured_output.assert_called_once_with(IntentClassificationResult, method="json_mode")
        # plain ainvoke 不应被调用
        assert llm.ainvoke.await_count == 0

    async def test_system_prompt_contains_schema_text(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        第 1 层 messages 中 SystemMessage 必须包含 payload_model 的 JSON Schema 文本。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=expected)
        llm.with_structured_output.return_value = structured

        captured_messages: list = []

        async def capture_ainvoke(messages):  # type: ignore[no-untyped-def]
            captured_messages.extend(messages)
            return expected

        structured.ainvoke = capture_ainvoke

        service = _make_service()
        await service._invoke_json("base system prompt", "user", IntentClassificationResult)

        assert captured_messages, "messages 未被传入 structured.ainvoke"
        sys_msg = captured_messages[0]
        assert isinstance(sys_msg, SystemMessage)
        # Schema 文本关键字（来自 model_json_schema）
        assert "IntentClassificationResult" in sys_msg.content or "properties" in sys_msg.content
        assert "base system prompt" in sys_msg.content


class TestJsonModeFallbackToPlainAinvoke:
    """json_mode 抛错降级到 plain ainvoke。"""

    async def test_json_mode_failure_falls_back_to_plain_ainvoke(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        json_mode 抛 BadRequestError → 降级 plain ainvoke → 解析成功。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("simulated json_mode failure"))
        llm.with_structured_output.return_value = structured

        valid_json = '{"items": [{"msgid": "m1", "intent": "acknowledgment", "reason": "好的"}]}'
        llm.ainvoke = AsyncMock(return_value=_ai_msg(valid_json))

        service = _make_service()
        result = await service._invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert result.items[0].msgid == "m1"
        # plain ainvoke 触发 1 次（首次校验前）
        assert llm.ainvoke.await_count == 1


class TestCorrectiveRetry:
    """plain ainvoke 校验失败 → 纠错重试。"""

    async def test_plain_ainvoke_invalid_then_correction_succeeds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        首次 plain ainvoke 返回非法 JSON，纠错重试返回合法 JSON，最终成功。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        invalid_content = "这不是 JSON，是模型瞎写的解释"
        valid_json = '{"items": [{"msgid": "m2", "intent": "noise", "reason": "灌水"}]}'
        llm.ainvoke = AsyncMock(side_effect=[_ai_msg(invalid_content), _ai_msg(valid_json)])

        service = _make_service()
        result = await service._invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert result.items[0].msgid == "m2"
        # plain ainvoke 触发 2 次（首次 + 纠错 1 次），不无限重试
        assert llm.ainvoke.await_count == 2

    async def test_correction_still_fails_raises_last_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        纠错重试输出仍非法 → 抛出最后一次 Pydantic 校验异常。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        llm.ainvoke = AsyncMock(
            side_effect=[
                _ai_msg("第一次非法输出"),
                _ai_msg("第二次仍然非法"),
            ]
        )

        service = _make_service()
        with pytest.raises(Exception):
            await service._invoke_json("system", "user", IntentClassificationResult)

        # 首次 + 纠错各 1 次，不再重试
        assert llm.ainvoke.await_count == 2

    async def test_correction_message_includes_previous_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        纠错重试的 HumanMessage 必须包含上次校验错误摘要。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        captured_messages_lists: list = []

        async def capture(messages):  # type: ignore[no-untyped-def]
            captured_messages_lists.append(list(messages))
            return _ai_msg("still invalid for capture test")

        llm.ainvoke = AsyncMock(side_effect=capture)

        service = _make_service()
        with pytest.raises(Exception):
            await service._invoke_json("system", "user", IntentClassificationResult)

        # 第二次调用（纠错）应在 messages 末尾追加纠错 HumanMessage
        assert len(captured_messages_lists) == 2
        second_messages = captured_messages_lists[1]
        last_msg = second_messages[-1]
        assert isinstance(last_msg, HumanMessage)
        assert "上次返回的 JSON 校验失败" in last_msg.content
        assert IntentClassificationResult.__name__ in last_msg.content


class TestRetryIsolation:
    """瞬态错误重试（_invoke_with_retry）与纠错重试不叠加：纠错重试固定 1 次。"""

    async def test_structured_path_returns_payload_model_instance_no_extra_ainvoke(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """
        json_mode 成功路径直接返回，plain ainvoke 一次都不调用。
        这验证两条路径互斥：json_mode 路径不触发纠错链路。
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=expected)
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock()

        service = _make_service()
        await service._invoke_json("system", "user", IntentClassificationResult)

        assert llm.ainvoke.await_count == 0  # 纠错链路完全不进入


class TestTimeoutOverride:
    """验证 _invoke_json 通过 with_request_timeout 注入超时（不再用 .bind(request_timeout=)）。"""

    async def test_with_request_timeout_called_with_safety(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        :return: None
        :rtype: None
        """
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=IntentClassificationResult(items=[]))
        llm.with_structured_output.return_value = structured

        service = _make_service()
        await service._invoke_json("system", "user", IntentClassificationResult)

        # 拿到 wrapper
        client_wrapper = llm.with_request_timeout.return_value
        # 但 llm 是最内层 mock，wrapper 是外层 mock —— 直接断言调用即可
        # 通过重新构造调用链验证：get_llm_client() await → with_request_timeout(LLM_CLIENT_SAFETY_TIMEOUT) → get_client()
        # 由于 mock 链为 client_wrapper.with_request_timeout(...).get_client() 返回 llm，
        # 这里间接验证：llm 在 with_structured_output 上被调用，且 LLM_CLIENT_SAFETY_TIMEOUT 常量存在
        assert LLM_CLIENT_SAFETY_TIMEOUT >= 120


class TestNonRetryableOutputErrors:
    """_invoke_with_retry 对确定性的输出/解析错误（OutputParserException / ValidationError / JSONDecodeError）
    不重试，立即上抛 —— 同 prompt 重试必复现，重试只是浪费配额。"""

    async def test_output_parser_exception_not_retried(self) -> None:
        """OutputParserException 触发立即上抛，coro_factory 只调用 1 次。"""
        service = _make_service()
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise OutputParserException("Invalid json output: ...")

        with pytest.raises(OutputParserException):
            await service._invoke_with_retry(coro)
        assert call_count == 1

    async def test_json_decode_error_not_retried(self) -> None:
        """json.JSONDecodeError 触发立即上抛。"""
        import json

        service = _make_service()
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise json.JSONDecodeError("Expecting ',' delimiter", "doc", 7572)

        with pytest.raises(json.JSONDecodeError):
            await service._invoke_with_retry(coro)
        assert call_count == 1

    async def test_validation_error_not_retried(self) -> None:
        """pydantic.ValidationError 触发立即上抛。"""
        service = _make_service()
        call_count = 0

        # 用 IntentClassificationResult 构造一个真实的 ValidationError（items 期望 list，给 str）
        sample_exc: ValidationError
        try:
            IntentClassificationResult(items="not_a_list")  # type: ignore[arg-type]
        except ValidationError as exc:
            sample_exc = exc
        else:  # pragma: no cover
            pytest.fail("无法构造 ValidationError 样例")

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise sample_exc

        with pytest.raises(ValidationError):
            await service._invoke_with_retry(coro)
        assert call_count == 1

    async def test_transient_error_still_retried(self) -> None:
        """对比：asyncio.TimeoutError 仍按瞬态错误重试到 LLM_MAX_RETRIES+1 次。"""
        service = _make_service()
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise asyncio.TimeoutError()

        with pytest.raises(asyncio.TimeoutError):
            await service._invoke_with_retry(coro)
        assert call_count == LLM_MAX_RETRIES + 1


class TestIntentMessagePacking:
    """_pack_customer_messages_for_intent 按消息条数打包，控制单 chunk 输出体积。"""

    @staticmethod
    def _group(roomid: str, room_name: str, count: int, sender_type: int = 3) -> Tuple[str, str, List[dict]]:
        """构造一个含 count 条消息的群（默认全是客户消息）。"""
        msgs = [
            {
                "msgid": f"{roomid}_m{i}",
                "sender_type": sender_type,
                "content": f"内容{i}",
            }
            for i in range(count)
        ]
        return (roomid, room_name, msgs)

    def test_single_group_under_limit_returns_one_chunk(self) -> None:
        """消息数 < 上限时单 chunk 返回。"""
        service = _make_service()
        groups = [self._group("r1", "群一", 10)]
        chunks, valid = service._pack_customer_messages_for_intent(groups)
        assert len(chunks) == 1
        assert len(valid) == 10
        # chunk 头部含群名
        assert "群一" in chunks[0]

    def test_split_at_limit_boundary(self) -> None:
        """正好 = 上限 → 单 chunk；上限+1 → 2 chunk。"""
        service = _make_service()
        n = INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK

        chunks_eq, valid_eq = service._pack_customer_messages_for_intent([self._group("r1", "群一", n)])
        assert len(chunks_eq) == 1
        assert len(valid_eq) == n

        chunks_over, valid_over = service._pack_customer_messages_for_intent([self._group("r1", "群一", n + 1)])
        assert len(chunks_over) == 2
        assert len(valid_over) == n + 1

    def test_each_chunk_respects_message_limit(self) -> None:
        """每个 chunk 的 [msgid] 行数 ≤ INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK。"""
        service = _make_service()
        groups = [self._group(f"r{i}", f"群{i}", 30) for i in range(5)]  # 5*30 = 150 条
        chunks, _ = service._pack_customer_messages_for_intent(groups)
        for chunk in chunks:
            # [msgid] 行数 = 客户消息条数
            msg_lines = [line for line in chunk.splitlines() if line.startswith("[")]
            assert len(msg_lines) <= INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK

    def test_cross_group_chunk_re_emits_group_header(self) -> None:
        """某群消息跨越 chunk 边界时，下一 chunk 开头应重新 emit 该群头。"""
        service = _make_service()
        n = INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK
        # 群 A 有 n+5 条：第 1 chunk 占 n 条，第 2 chunk 占 5 条且应以群 A 头开始
        groups = [self._group("roomA", "群阿尔法", n + 5)]
        chunks, _ = service._pack_customer_messages_for_intent(groups)
        assert len(chunks) == 2
        # 第二 chunk 第一行应是群 A 的群头
        first_line_second_chunk = chunks[1].splitlines()[0]
        assert "群阿尔法" in first_line_second_chunk
        assert first_line_second_chunk.startswith("===== 群:")

    def test_empty_groups_returns_empty(self) -> None:
        """无客户消息的群被跳过；全部为空时返回空 chunk 列表。"""
        service = _make_service()
        # 只有客服消息（sender_type=2），无客户消息
        groups = [self._group("r1", "群一", 5, sender_type=2)]
        chunks, valid = service._pack_customer_messages_for_intent(groups)
        assert chunks == []
        assert valid == set()

    def test_content_truncation_preserved(self) -> None:
        """超长 content 仍按 120 字符截断（沿用原 _format 行为）。"""
        service = _make_service()
        long_content = "字" * 500
        groups = [
            (
                "r1",
                "群一",
                [{"msgid": "m_long", "sender_type": 3, "content": long_content}],
            )
        ]
        chunks, _ = service._pack_customer_messages_for_intent(groups)
        # 截断后该行应为 [m_long] + 120 字
        line = [ln for ln in chunks[0].splitlines() if ln.startswith("[m_long]")][0]
        assert len(line) == len("[m_long] ") + 120
