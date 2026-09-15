#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_llm_invoker.py
# @Author: 万思磊
# @Date: 2026/8/18
# @Desc: 聊天分析报告 LLM 调用模块（invoker）单元测试 — json_mode include_raw 链路 + plain ainvoke 兜底 +
#        二次纠错 + 瞬态重试 + token 用量记录 + 并发 map_reduce + 参数常量与 JSON 格式规则

import asyncio
import json
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.agents.chat_analysis_report import invoker
from app.agents.chat_analysis_report.invoker import (
    JSON_FORMAT_RULES,
    LLM_CLIENT_SAFETY_TIMEOUT,
    LLM_CONCURRENCY,
    LLM_MAX_RETRIES,
    LLM_PER_ATTEMPT_TIMEOUTS,
    MAX_TRANSCRIPT_CHARS,
    UsageTracker,
    build_json_mode_system_prompt,
    invoke_json,
    invoke_with_retry,
    map_invoke,
    split_transcript,
    strip_code_fence,
)
from app.agents.chat_analysis_report.schemas import (
    DemandAnalysisResult,
    DemandTopic,
    IntentClassificationResult,
    MessageIntentItem,
)
from utils.logger_setup import logger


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
    monkeypatch.setattr("app.agents.chat_analysis_report.invoker.get_llm_client", async_get)
    return llm


def _raw_msg(content: str, usage: Optional[Dict[str, int]] = None) -> MagicMock:
    """构造 AIMessage-like mock，content 为字符串，可带 usage_metadata。"""
    msg = MagicMock()
    msg.content = content
    msg.usage_metadata = usage
    return msg


def _structured_container(
    parsed: Any,
    usage: Optional[Dict[str, int]] = None,
    parsing_error: Optional[Exception] = None,
) -> Dict[str, Any]:
    """构造 include_raw=True 时 with_structured_output.ainvoke 的返回 dict。"""
    return {
        "raw": _raw_msg("", usage),
        "parsed": parsed,
        "parsing_error": parsing_error,
    }


def _ai_msg(content: str, usage: Optional[Dict[str, int]] = None) -> MagicMock:
    """构造 plain ainvoke 返回的 AIMessage-like mock。"""
    return _raw_msg(content, usage)


# ─ 参数常量（超时 10 倍 / 并发 200）──────────────────────────────────


class TestInvokerConstants:
    """超时表、并发上限、安全网超时取值。"""

    def test_escalating_timeouts_are_ten_x(self) -> None:
        """递增超时表为基准 (60, 90, 120) 的 10 倍。"""
        assert LLM_PER_ATTEMPT_TIMEOUTS == (600, 900, 1200)

    def test_safety_timeout_is_max_plus_ten(self) -> None:
        """客户端安全网超时 = 最大重试超时 + 10s。"""
        assert LLM_CLIENT_SAFETY_TIMEOUT == max(LLM_PER_ATTEMPT_TIMEOUTS) + 10 == 1210

    def test_concurrency_restored_to_200(self) -> None:
        """并发协程上限恢复为 200。"""
        assert LLM_CONCURRENCY == 200


# ─ JSON 格式规则注入 ────────────────────────────────────────────────


class TestJsonFormatRules:
    """build_json_mode_system_prompt 注入逐条 JSON 硬性规则与 Schema。"""

    def test_prompt_contains_json_rules(self) -> None:
        """system prompt 含逐条 JSON 规则（合法 JSON 对象/禁止围栏/转义/闭合）。"""
        prompt = build_json_mode_system_prompt("base", IntentClassificationResult)
        assert "base" in prompt
        assert "合法 JSON 对象" in prompt
        assert "```" in prompt  # 禁止围栏条款
        assert "转义" in prompt
        assert "闭合" in prompt
        assert "IntentClassificationResult" in prompt or "properties" in prompt

    def test_rules_constant_covers_key_requirements(self) -> None:
        """JSON_FORMAT_RULES 常量覆盖关键规则关键词。"""
        assert "双引号" in JSON_FORMAT_RULES
        assert "JSON Schema" in JSON_FORMAT_RULES


# ─ json_mode include_raw 主链路 ─────────────────────────────────────


class TestJsonModeHappyPath:
    """第 1 层 json_mode（include_raw）结构化输出直接成功。"""

    async def test_json_mode_returns_validated_payload(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """json_mode 走通时返回 payload_model 实例，不触发 plain ainvoke。"""
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[MessageIntentItem(msgid="m1", intent="consultation")])
        structured = MagicMock(name="json_mode_runnable")
        structured.ainvoke = AsyncMock(return_value=_structured_container(expected))
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock()

        result = await invoke_json("system", "user", IntentClassificationResult)

        assert result is expected
        llm.with_structured_output.assert_called_once_with(
            IntentClassificationResult, method="json_mode", include_raw=True
        )
        assert llm.ainvoke.await_count == 0

    async def test_system_prompt_contains_schema_and_rules(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """第 1 层 messages 的 SystemMessage 必须包含 JSON Schema 与格式规则文本。"""
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=_structured_container(expected))
        llm.with_structured_output.return_value = structured

        captured_messages: List[Any] = []

        async def capture_ainvoke(messages):  # type: ignore[no-untyped-def]
            captured_messages.extend(messages)
            return _structured_container(expected)

        structured.ainvoke = capture_ainvoke

        await invoke_json("base system prompt", "user", IntentClassificationResult)

        assert captured_messages, "messages 未被传入 structured.ainvoke"
        sys_msg = captured_messages[0]
        assert isinstance(sys_msg, SystemMessage)
        assert "IntentClassificationResult" in sys_msg.content or "properties" in sys_msg.content
        assert "base system prompt" in sys_msg.content

    async def test_parsing_error_triggers_plain_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """include_raw 返回 parsing_error 非空时按解析失败语义触发 plain ainvoke 降级。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(
            return_value=_structured_container(None, parsing_error=OutputParserException("bad json"))
        )
        llm.with_structured_output.return_value = structured
        valid_json = '{"items": [{"msgid": "m1", "intent": "noise", "reason": "灌水"}]}'
        llm.ainvoke = AsyncMock(return_value=_ai_msg(valid_json))

        result = await invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert result.items[0].msgid == "m1"
        assert llm.ainvoke.await_count == 1


# ─ plain ainvoke 兜底与纠错 ─────────────────────────────────────────


class TestJsonModeFallbackToPlainAinvoke:
    """json_mode 抛错降级到 plain ainvoke。"""

    async def test_json_mode_failure_falls_back_to_plain_ainvoke(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """json_mode 抛 RuntimeError → 降级 plain ainvoke → 解析成功。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("simulated json_mode failure"))
        llm.with_structured_output.return_value = structured

        valid_json = '{"items": [{"msgid": "m1", "intent": "acknowledgment", "reason": "好的"}]}'
        llm.ainvoke = AsyncMock(return_value=_ai_msg(valid_json))

        result = await invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert result.items[0].msgid == "m1"
        assert llm.ainvoke.await_count == 1


class TestCorrectiveRetry:
    """plain ainvoke 校验失败 → 纠错重试（固定 1 次，不递归）。"""

    async def test_plain_ainvoke_invalid_then_correction_succeeds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """首次 plain ainvoke 返回非法 JSON，纠错重试返回合法 JSON，最终成功。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        invalid_content = "这不是 JSON，是模型瞎写的解释"
        valid_json = '{"items": [{"msgid": "m2", "intent": "noise", "reason": "灌水"}]}'
        llm.ainvoke = AsyncMock(side_effect=[_ai_msg(invalid_content), _ai_msg(valid_json)])

        result = await invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert result.items[0].msgid == "m2"
        assert llm.ainvoke.await_count == 2

    async def test_correction_still_fails_raises_last_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """纠错重试输出仍非法 → 抛出最后一次 Pydantic 校验异常。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        llm.ainvoke = AsyncMock(side_effect=[_ai_msg("第一次非法输出"), _ai_msg("第二次仍然非法")])

        with pytest.raises(Exception):
            await invoke_json("system", "user", IntentClassificationResult)
        assert llm.ainvoke.await_count == 2

    async def test_correction_message_includes_previous_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """纠错重试的 HumanMessage 必须包含上次校验错误摘要。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured

        captured_messages_lists: List[List[Any]] = []

        async def capture(messages):  # type: ignore[no-untyped-def]
            captured_messages_lists.append(list(messages))
            return _ai_msg("still invalid for capture test")

        llm.ainvoke = AsyncMock(side_effect=capture)

        with pytest.raises(Exception):
            await invoke_json("system", "user", IntentClassificationResult)

        assert len(captured_messages_lists) == 2
        last_msg = captured_messages_lists[1][-1]
        assert isinstance(last_msg, HumanMessage)
        assert "上次返回的 JSON 校验失败" in last_msg.content
        assert IntentClassificationResult.__name__ in last_msg.content


# ─ 瞬态重试策略 ─────────────────────────────────────────────────────


class TestRetryIsolation:
    """json_mode 成功路径不进入纠错链路。"""

    async def test_structured_path_returns_payload_no_extra_ainvoke(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """json_mode 成功路径直接返回，plain ainvoke 一次都不调用。"""
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=_structured_container(expected))
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock()

        await invoke_json("system", "user", IntentClassificationResult)
        assert llm.ainvoke.await_count == 0


class TestInvokeWithRetryTransientPolicy:
    """invoke_with_retry：瞬态重试 / 确定性输出错误不重试 / 4xx 不重试。"""

    async def test_transient_error_still_retried(self) -> None:
        """asyncio.TimeoutError 按瞬态错误重试到 LLM_MAX_RETRIES+1 次。"""
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise asyncio.TimeoutError()

        with pytest.raises(asyncio.TimeoutError):
            await invoke_with_retry(coro)
        assert call_count == LLM_MAX_RETRIES + 1

    async def test_output_parser_exception_not_retried(self) -> None:
        """OutputParserException 触发立即上抛，coro_factory 只调用 1 次。"""
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise OutputParserException("Invalid json output: ...")

        with pytest.raises(OutputParserException):
            await invoke_with_retry(coro)
        assert call_count == 1

    async def test_json_decode_error_not_retried(self) -> None:
        """json.JSONDecodeError 触发立即上抛。"""
        call_count = 0

        async def coro() -> Any:
            nonlocal call_count
            call_count += 1
            raise json.JSONDecodeError("Expecting ',' delimiter", "doc", 7572)

        with pytest.raises(json.JSONDecodeError):
            await invoke_with_retry(coro)
        assert call_count == 1

    async def test_validation_error_not_retried(self) -> None:
        """pydantic.ValidationError 触发立即上抛。"""
        call_count = 0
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
            await invoke_with_retry(coro)
        assert call_count == 1

    async def test_retries_transient_then_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """未知异常按瞬态错误重试；耗尽后上抛最后一次异常。"""
        monkeypatch.setattr(invoker.asyncio, "sleep", AsyncMock(return_value=None))
        calls = {"n": 0}

        async def flaky() -> Any:
            calls["n"] += 1
            raise RuntimeError("transient")

        with pytest.raises(RuntimeError, match="transient"):
            await invoke_with_retry(flaky)
        assert calls["n"] == LLM_MAX_RETRIES + 1

    async def test_does_not_retry_4xx(self) -> None:
        """4xx（非 429）APIStatusError 立即上抛，不重试。"""
        from openai import APIStatusError

        fake_response = MagicMock(status_code=400, headers={})
        fake_response.json = lambda: {"error": {"message": "bad"}}
        fake_response.text = '{"error":{"message":"bad"}}'
        api_err = APIStatusError("bad request", response=fake_response, body=None)

        calls = {"n": 0}

        async def always_400() -> Any:
            calls["n"] += 1
            raise api_err

        with pytest.raises(APIStatusError):
            await invoke_with_retry(always_400)
        assert calls["n"] == 1

    async def test_escalating_timeouts_sequence(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """每次尝试的超时遵循 LLM_PER_ATTEMPT_TIMEOUTS 递增序列；首次超时第二次成功即返回。"""
        captured_timeouts: List[float] = []

        async def fake_wait_for(coro, timeout):  # type: ignore[no-untyped-def]
            captured_timeouts.append(timeout)
            return await coro

        monkeypatch.setattr(invoker.asyncio, "wait_for", fake_wait_for)
        monkeypatch.setattr(invoker.asyncio, "sleep", AsyncMock(return_value=None))
        state = {"n": 0}

        async def coro() -> Any:
            state["n"] += 1
            if state["n"] == 1:
                raise asyncio.TimeoutError()
            return "success"

        result = await invoke_with_retry(coro)
        assert result == "success"
        assert captured_timeouts == [
            LLM_PER_ATTEMPT_TIMEOUTS[0],
            LLM_PER_ATTEMPT_TIMEOUTS[1],
        ]

    async def test_backoff_has_jitter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """退避 = base * (attempt+1) + random.uniform(0, 0.5)。"""
        sleep_calls: List[float] = []

        async def fake_sleep(seconds):  # type: ignore[no-untyped-def]
            sleep_calls.append(seconds)

        monkeypatch.setattr(invoker.asyncio, "sleep", fake_sleep)
        jitter_values = iter([0.1, 0.3])
        monkeypatch.setattr(invoker.random, "uniform", lambda _a, _b: next(jitter_values))

        async def fake_wait_for(coro, timeout):  # type: ignore[no-untyped-def]
            coro.close()
            raise asyncio.TimeoutError()

        monkeypatch.setattr(invoker.asyncio, "wait_for", fake_wait_for)

        async def always_timeout() -> Any:
            return "never"

        with pytest.raises(asyncio.TimeoutError):
            await invoke_with_retry(always_timeout)
        # attempt 0 失败后 sleep = 1.0*1 + 0.1 = 1.1；attempt 1 失败后 sleep = 1.0*2 + 0.3 = 2.3
        assert sleep_calls == [1.1, 2.3]


# ─ 围栏归一化与切块 ────────────────────────────────────────────────


class TestStripCodeFence:
    """验证 strip_code_fence 对各类围栏结构的处理。"""

    def test_plain_json_is_returned_unchanged(self) -> None:
        assert strip_code_fence('{"a": 1}') == '{"a": 1}'

    def test_json_fence_is_stripped(self) -> None:
        assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'

    def test_uppercase_json_fence_is_stripped(self) -> None:
        assert strip_code_fence('```JSON\n{"a": 1}\n```') == '{"a": 1}'

    def test_bare_fence_is_stripped(self) -> None:
        assert strip_code_fence('```\n{"a": 1}\n```') == '{"a": 1}'

    def test_incomplete_fence_is_left_unchanged(self) -> None:
        text = '```json\n{"a": 1}'
        assert strip_code_fence(text) == text

    def test_non_fence_prefix_is_left_unchanged(self) -> None:
        text = "```python\nprint(1)\n```"
        assert strip_code_fence(text) == text


class TestSplitTranscript:
    """验证 split_transcript 切块行为。"""

    def test_short_text_is_single_chunk(self) -> None:
        assert split_transcript("短文本") == ["短文本"]

    def test_long_text_is_split_into_multiple_chunks(self) -> None:
        line = "x" * 200 + "\n"
        text = "\n\n".join([line] * 200)  # 远超 MAX_TRANSCRIPT_CHARS
        chunks = split_transcript(text)
        assert len(chunks) > 1
        assert all(len(c) <= MAX_TRANSCRIPT_CHARS for c in chunks)
        assert sum(len(c) for c in chunks) <= len(text)


# ─ token 用量提取与记录 ────────────────────────────────────────────


class TestUsageTracking:
    """usage_metadata 提取 / 缺失降级 / 累计与日志。"""

    def test_extract_usage_reads_usage_metadata(self) -> None:
        raw = _raw_msg("", {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200})
        assert invoker._extract_usage(raw) == {
            "input_tokens": 1000,
            "output_tokens": 200,
            "total_tokens": 1200,
        }

    def test_extract_usage_missing_metadata_returns_empty(self) -> None:
        raw = MagicMock()
        del raw.usage_metadata
        with pytest.raises(AttributeError):
            _ = raw.usage_metadata
        raw2 = _raw_msg("", None)  # usage_metadata = None
        assert invoker._extract_usage(raw2) == {}

    def test_tracker_record_and_merge(self) -> None:
        a = UsageTracker()
        a.record({"input_tokens": 100, "output_tokens": 20, "total_tokens": 120})
        a.record({"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})
        assert (a.calls, a.input_tokens, a.output_tokens, a.total_tokens) == (
            2,
            101,
            22,
            123,
        )

        b = UsageTracker()
        b.record({"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})
        a.merge(b)
        assert (a.calls, a.input_tokens, a.output_tokens, a.total_tokens) == (
            3,
            111,
            27,
            138,
        )

    async def test_invoke_json_records_usage_and_logs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """json_mode 成功调用后输出含 label 与 token 数的用量日志，并写入 tracker。"""
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        usage = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=_structured_container(expected, usage=usage))
        llm.with_structured_output.return_value = structured

        sink: List[Dict[str, Any]] = []
        sink_id = logger.add(lambda message: sink.append(message.record), level="INFO")
        tracker = UsageTracker()
        try:
            await invoke_json(
                "system",
                "user",
                IntentClassificationResult,
                usage_label="MyLabel",
                usage_tracker=tracker,
            )
        finally:
            logger.remove(sink_id)

        assert (tracker.calls, tracker.input_tokens, tracker.total_tokens) == (
            1,
            1000,
            1200,
        )
        usage_record = next(rec for rec in sink if "LLM 调用用量" in rec["message"])
        assert "label=MyLabel" in usage_record["message"]
        assert "input_tokens=1000" in usage_record["message"]
        assert "total_tokens=1200" in usage_record["message"]

    async def test_usage_metadata_missing_does_not_raise(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """响应不含 usage_metadata 时安全记 0，不影响调用结果返回。"""
        llm = _mock_llm_chain(monkeypatch)
        expected = IntentClassificationResult(items=[])
        structured = MagicMock()
        structured.ainvoke = AsyncMock(return_value=_structured_container(expected, usage=None))
        llm.with_structured_output.return_value = structured

        tracker = UsageTracker()
        result = await invoke_json("system", "user", IntentClassificationResult, usage_tracker=tracker)
        assert result is expected
        assert (
            tracker.calls,
            tracker.input_tokens,
            tracker.output_tokens,
            tracker.total_tokens,
        ) == (1, 0, 0, 0)

    async def test_map_invoke_logs_dimension_aggregate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """map_invoke 完成后输出维度聚合日志，并把维度用量并入报告级 tracker。"""
        usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}

        async def fake_invoke_json(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            invoker._record_usage(usage, usage_label or payload_model.__name__, usage_tracker)
            return DemandAnalysisResult(topics=[DemandTopic(topic=user_prompt[-1], count=1)])

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", fake_invoke_json)
        sink: List[Dict[str, Any]] = []
        sink_id = logger.add(lambda message: sink.append(message.record), level="INFO")
        report_tracker = UsageTracker()
        try:
            results = await map_invoke(
                "D",
                DemandAnalysisResult,
                ["c0", "c1", "c2"],
                "DemandAnalysisResult",
                usage_tracker=report_tracker,
            )
        finally:
            logger.remove(sink_id)

        assert [r.topics[0].topic for r in results] == ["0", "1", "2"]
        assert (report_tracker.calls, report_tracker.input_tokens) == (3, 30)
        agg_record = next(rec for rec in sink if "LLM 用量聚合" in rec["message"])
        assert "dimension=DemandAnalysisResult" in agg_record["message"]
        assert "calls=3" in agg_record["message"]


# ─ map_invoke 并发与失败隔离 ────────────────────────────────────────


class TestMapInvoke:
    """map_invoke：顺序保持 / 单块失败隔离。"""

    async def test_preserves_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def fake_invoke_json(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            return DemandAnalysisResult(topics=[DemandTopic(topic=user_prompt[-1], count=1)])

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", fake_invoke_json)
        results = await map_invoke("D", DemandAnalysisResult, ["chunk-0", "chunk-1", "chunk-2"], "D")
        assert [r.topics[0].topic for r in results] == ["0", "1", "2"]

    async def test_isolates_single_chunk_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        call_count = {"n": 0}

        async def flaky_invoke(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            if "fail" in user_prompt:
                raise RuntimeError("simulated provider error")
            return DemandAnalysisResult(topics=[DemandTopic(topic=user_prompt[-1], count=1)])

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", flaky_invoke)
        sink: List[Dict[str, Any]] = []
        sink_id = logger.add(lambda message: sink.append(message.record), level="WARNING")
        try:
            results = await map_invoke("D", DemandAnalysisResult, ["chunk-0", "chunk-fail", "chunk-2"], "D")
        finally:
            logger.remove(sink_id)

        assert [r.topics[0].topic for r in results] == ["0", "2"]
        assert any("LLM 分块失败" in rec["message"] for rec in sink)
        assert call_count["n"] == 3

    async def test_semaphore_limits_concurrency(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """并发受 LLM_CONCURRENCY 信号量约束（用小信号量验证机制生效）。"""
        monkeypatch.setattr(invoker, "LLM_CONCURRENCY", 2)
        active = {"now": 0, "peak": 0}

        async def slow_invoke(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            active["now"] += 1
            active["peak"] = max(active["peak"], active["now"])
            await asyncio.sleep(0.01)
            active["now"] -= 1
            return DemandAnalysisResult()

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", slow_invoke)
        await map_invoke("D", DemandAnalysisResult, ["c"] * 6, "D")
        assert active["peak"] <= 2


# ─ 逐项容错解析（_lenient_parse_payload）────────────────────────


class TestLenientItemParsing:
    """单条目坏不再炸整块：json_mode/plain 双路径先剔除坏条目救回，避免整块重调。"""

    @staticmethod
    def _bad_item_items() -> List[Dict[str, Any]]:
        # 线上实测失败形态：个别条目 msgid 抄写错位（尾部多逗号）且 intent 缺失
        items = [{"msgid": f"m{i}", "intent": "consultation"} for i in range(49)]
        items.insert(28, {"msgid": "4865311036274816_external,", "reason": "x"})
        return items

    async def test_json_mode_parse_error_salvages_bad_item(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """json_mode 整块校验失败时剔除坏条目救回，不触发 plain ainvoke 整块重调。"""
        llm = _mock_llm_chain(monkeypatch)
        raw_json = json.dumps({"items": self._bad_item_items()}, ensure_ascii=False)
        usage = {"input_tokens": 100, "output_tokens": 200, "total_tokens": 300}
        structured = MagicMock()
        structured.ainvoke = AsyncMock(
            return_value={
                "raw": _raw_msg(raw_json, usage),
                "parsed": None,
                "parsing_error": OutputParserException("validation failed"),
            }
        )
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock()
        tracker = UsageTracker()

        result = await invoke_json("system", "user", IntentClassificationResult, usage_tracker=tracker)

        assert isinstance(result, IntentClassificationResult)
        assert len(result.items) == 49  # 50 条中 1 条坏条目被剔除
        assert llm.ainvoke.await_count == 0  # 不再整块重调
        assert (tracker.calls, tracker.wasted_calls) == (1, 0)  # 救回按正常用量入账

    async def test_unparseable_output_records_wasted_then_falls_back(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JSON 完全不可解析时废弃用量入账（token 已计费），再降级 plain ainvoke。"""
        llm = _mock_llm_chain(monkeypatch)
        usage = {"input_tokens": 100, "output_tokens": 8800, "total_tokens": 8900}
        structured = MagicMock()
        structured.ainvoke = AsyncMock(
            return_value={
                "raw": _raw_msg("截断的半截 JSON{{{" + "x" * 3000, usage),
                "parsed": None,
                "parsing_error": OutputParserException("invalid json"),
            }
        )
        llm.with_structured_output.return_value = structured
        valid_json = '{"items": [{"msgid": "m1", "intent": "noise"}]}'
        llm.ainvoke = AsyncMock(return_value=_ai_msg(valid_json))
        tracker = UsageTracker()

        result = await invoke_json("system", "user", IntentClassificationResult, usage_tracker=tracker)

        assert isinstance(result, IntentClassificationResult)
        assert llm.ainvoke.await_count == 1  # 降级重调一次
        assert tracker.wasted_calls == 1  # 失败调用已计费 token 入废弃账
        assert tracker.wasted_output_tokens == 8800
        assert tracker.calls == 1  # 降级调用按正常用量入账

    async def test_plain_ainvoke_lenient_salvage_avoids_corrective(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """plain ainvoke 整块校验失败先容错救回，不进入纠错重试（省一次调用）。"""
        llm = _mock_llm_chain(monkeypatch)
        structured = MagicMock()
        structured.ainvoke = AsyncMock(side_effect=RuntimeError("json_mode unavailable"))
        llm.with_structured_output.return_value = structured
        llm.ainvoke = AsyncMock(return_value=_ai_msg(json.dumps({"items": self._bad_item_items()})))

        result = await invoke_json("system", "user", IntentClassificationResult)

        assert isinstance(result, IntentClassificationResult)
        assert len(result.items) == 49
        assert llm.ainvoke.await_count == 1  # 无纠错重试


# ─ 废弃用量累计 ─────────────────────────────────────────────────


class TestWastedUsageTracking:
    """UsageTracker wasted 字段的记录与合并。"""

    def test_tracker_wasted_record_and_merge(self) -> None:
        """record_wasted 累计、merge 并入 wasted 字段。"""
        a = UsageTracker()
        a.record_wasted({"input_tokens": 10, "output_tokens": 30, "total_tokens": 40})
        b = UsageTracker()
        b.record_wasted({"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})
        a.merge(b)
        assert (a.wasted_calls, a.wasted_input_tokens, a.wasted_output_tokens) == (2, 11, 32)


# ─ 失败块二分重试 ────────────────────────────────────────────────


class TestBisectRetry:
    """map_invoke 块失败后对半切分重试；最小粒度放弃。"""

    @staticmethod
    def _multiline_chunk(line_count: int = 50) -> str:
        lines = [f"[{i:03d}] 客户咨询内容测试" for i in range(line_count)]
        return "\n".join(lines)

    async def test_failed_chunk_bisected_and_recovered(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """父块（长文本）失败 → 对半切分 → 两个子块成功，结果按序合并、无丢弃。"""
        chunk = self._multiline_chunk()
        assert len(chunk) >= 400  # 满足二分最小块要求
        calls = {"n": 0}

        async def fake_invoke_json(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if len(user_prompt) > 500:  # 父块长 → 失败；子块短 → 成功
                raise RuntimeError("simulated provider error")
            return DemandAnalysisResult(topics=[DemandTopic(topic=f"t{calls['n']}", count=1)])

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", fake_invoke_json)
        sink: List[Dict[str, Any]] = []
        sink_id = logger.add(lambda message: sink.append(message.record), level="INFO")
        try:
            results = await map_invoke("D", DemandAnalysisResult, [chunk], "D")
        finally:
            logger.remove(sink_id)

        assert calls["n"] == 3  # 父块 1 次 + 两个子块各 1 次
        assert [t.topic for t in [r.topics[0] for r in results]] == ["t2", "t3"]
        assert any("LLM 分块二分重试" in rec["message"] for rec in sink)

    async def test_min_size_chunk_failure_still_dropped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """单行小块不可再分：失败即丢弃（不无限二分）。"""
        calls = {"n": 0}

        async def always_fail(system_prompt, user_prompt, payload_model, usage_label=None, usage_tracker=None):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            raise RuntimeError("boom")

        monkeypatch.setattr("app.agents.chat_analysis_report.invoker.invoke_json", always_fail)
        results = await map_invoke("D", DemandAnalysisResult, ["tiny-fail-line"], "D")
        assert results == []
        assert calls["n"] == 1  # 未发生二分重试
