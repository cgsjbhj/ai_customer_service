#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_service.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告服务的确定性收尾消息过滤 + map_reduce 文档链测试

import asyncio
from datetime import date
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.chat_analysis_report.schemas import (
    CustomerSegmentationResult,
    DemandAnalysisResult,
    DemandTopic,
    IntentClassificationResult,
    MessageIntentItem,
    SentimentAnalysisResult,
    SentimentItem,
)
from app.services.chat_analysis_report import (
    ChatAnalysisReportService,
    MAX_TRANSCRIPT_CHARS,
    CST,
    SLOT_LABELS,
    TIME_SLOTS,
)
from utils.logger_setup import logger


Groups = List[Tuple[str, str, List[Dict[str, Any]]]]


def _customer_message(msgid: str, content: str) -> Dict[str, Any]:
    """
    构造客户消息。
    :param msgid: 消息 ID
    :type msgid: str
    :param content: 消息内容
    :type content: str
    :return: 客户消息字典
    :rtype: Dict[str, Any]
    """
    return {"msgid": msgid, "sender_type": 3, "content": content}


class TestDeterministicEndingFilter:
    """验证收尾消息不依赖 LLM 的精确过滤。"""

    def test_exact_ending_message_is_excluded(self) -> None:
        """
        标准化后的精确收尾语应被排除。
        :return: None
        :rtype: None
        """
        groups: Groups = [("room-1", "群一", [_customer_message("m1", " 好的！ ")])]

        assert ChatAnalysisReportService._deterministic_ending_msgids(groups) == {"m1"}

    def test_consultation_containing_ending_phrase_is_not_excluded(self) -> None:
        """
        含收尾词但仍有咨询内容的消息必须保留。
        :return: None
        :rtype: None
        """
        groups: Groups = [("room-1", "群一", [_customer_message("m1", "好的，那退款什么时候到账？")])]

        assert ChatAnalysisReportService._deterministic_ending_msgids(groups) == set()


@pytest.mark.asyncio
async def test_process_slot_skip_llm_keeps_deterministic_exclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    skip_llm 路径仍应过滤精确收尾语，且不得调用任何 LLM 分析。
    :return: None
    :rtype: None
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisReportService(db)
    record = SimpleNamespace(
        roomid="room-1",
        room_name="群一",
        messages_json=[_customer_message("ending", "好的")],
    )
    service._load_group_records = AsyncMock(return_value=[record])
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(return_value=([], {"excluded_msgids": ["ending"], "excluded_count": 1}))
    service._map_department_names = AsyncMock(return_value={})
    service._classify_message_intents = AsyncMock(side_effect=AssertionError("不得调用 LLM 意图分类"))
    service._analyze_demand = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_sentiment = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_service_quality = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_product_issues = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_risk = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_segmentation = AsyncMock(side_effect=AssertionError("不得调用 LLM"))

    result = await service.process_slot(date(2026, 8, 1), "day", skip_llm=True, markdown=False)

    assert result == "succeeded"
    assert service._build_events.await_args.args[3] == {"ending"}
    service._classify_message_intents.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_dimension_failure_logs_traceback() -> None:
    """
    LLM 分块失败日志必须包含维度、异常详情和 Loguru traceback。
    :return: None
    :rtype: None
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"
    service._invoke_json = AsyncMock(side_effect=TimeoutError("LLM timed out"))
    captured: List[Dict[str, Any]] = []
    sink_id = logger.add(lambda message: captured.append(message.record), level="WARNING")
    try:
        result = await service._run_dimension(
            [
                (
                    "room-1",
                    "群一",
                    [
                        {
                            **_customer_message("m1", "咨询"),
                            "msgtime": 1,
                            "from_user": "customer",
                        }
                    ],
                )
            ],
            "prompt",
            DemandAnalysisResult,
            "topics",
        )
    finally:
        logger.remove(sink_id)

    assert result == DemandAnalysisResult()
    failure_record = next(record for record in captured if "LLM 分块失败" in record["message"])
    assert "date=2026-08-01" in failure_record["message"]
    assert "slot=day" in failure_record["message"]
    assert "error_type=TimeoutError" in failure_record["message"]
    assert "LLM timed out" in failure_record["message"]
    assert failure_record["exception"].type is TimeoutError


# ── 围栏归一化（结构化输出退化时的兜底）──────────────────────────────


class TestStripCodeFence:
    """验证 _strip_code_fence 对各类围栏结构的处理。"""

    def test_plain_json_is_returned_unchanged(self) -> None:
        """无围栏的 JSON 原样返回。"""
        assert ChatAnalysisReportService._strip_code_fence('{"a": 1}') == '{"a": 1}'

    def test_json_fence_is_stripped(self) -> None:
        """带 json 语言标签的围栏被剥离。"""
        text = '```json\n{"a": 1}\n```'
        assert ChatAnalysisReportService._strip_code_fence(text) == '{"a": 1}'

    def test_uppercase_json_fence_is_stripped(self) -> None:
        """大写 JSON 标签同样被剥离。"""
        text = '```JSON\n{"a": 1}\n```'
        assert ChatAnalysisReportService._strip_code_fence(text) == '{"a": 1}'

    def test_bare_fence_is_stripped(self) -> None:
        """无语言标签的围栏也被剥离。"""
        text = '```\n{"a": 1}\n```'
        assert ChatAnalysisReportService._strip_code_fence(text) == '{"a": 1}'

    def test_incomplete_fence_is_left_unchanged(self) -> None:
        """只有开围栏无闭围栏的不算围栏，原样交给 Pydantic。"""
        text = '```json\n{"a": 1}'
        assert ChatAnalysisReportService._strip_code_fence(text) == text

    def test_non_fence_prefix_is_left_unchanged(self) -> None:
        """以 ``` 开头但首行非标准围栏的不动。"""
        text = "```python\nprint(1)\n```"
        assert ChatAnalysisReportService._strip_code_fence(text) == text


# ── 文本切块（RecursiveCharacterTextSplitter）──────────────────────


class TestSplitTranscript:
    """验证 _split_transcript 在不同输入长度下的切块行为。"""

    def test_short_text_is_single_chunk(self) -> None:
        """短文本返回单块。"""
        service = ChatAnalysisReportService(AsyncMock())
        chunks = service._split_transcript("短文本")
        assert chunks == ["短文本"]

    def test_long_text_is_split_into_multiple_chunks(self) -> None:
        """超长文本被切成多块，每块不超过 MAX_TRANSCRIPT_CHARS。"""
        service = ChatAnalysisReportService(AsyncMock())
        # 用空行分隔避免单行过长
        line = "x" * 200 + "\n"
        text = "\n\n".join([line] * 200)  # 远超 MAX_TRANSCRIPT_CHARS
        chunks = service._split_transcript(text)
        assert len(chunks) > 1
        assert all(len(c) <= MAX_TRANSCRIPT_CHARS for c in chunks)
        # 不丢失内容
        assert sum(len(c) for c in chunks) <= len(text)


# ─ _invoke_json 结构化输出 + 兜底 ──────────────────────────────────


def _build_structured_llm_mock(
    structured_return: Any,
    plain_return: Any = None,
    structured_side_effect: Any = None,
) -> MagicMock:
    """
    构造一个伪 LLM：
    - with_structured_output(model, method=...).ainvoke(...) 返回 structured_return（或抛 structured_side_effect）
    - ainvoke(...) 返回 plain_return（用于 plain 文本兜底路径）
    :param structured_return: 结构化输出 ainvoke 返回值
    :type structured_return: Any
    :param plain_return: plain ainvoke 返回值（包装成 AIMessage）
    :type plain_return: Any
    :param structured_side_effect: 结构化输出要抛的异常（优先于 return）
    :type structured_side_effect: Any
    :return: 伪 LLM MagicMock
    :rtype: MagicMock
    """
    runnable = MagicMock()
    if structured_side_effect is not None:
        runnable.ainvoke = AsyncMock(side_effect=structured_side_effect)
    else:
        runnable.ainvoke = AsyncMock(return_value=structured_return)
    llm = MagicMock()
    llm.with_structured_output = MagicMock(return_value=runnable)
    if plain_return is not None:
        from langchain_core.messages import AIMessage

        llm.ainvoke = AsyncMock(return_value=AIMessage(content=plain_return))
    return llm


def _patch_invoke_json_llm(monkeypatch: pytest.MonkeyPatch, llm: MagicMock) -> None:
    """
    patch ``app.services.chat_analysis_report.get_llm_client`` 以让
    ``(await get_llm_client()).with_request_timeout(N).get_client()`` 返回 ``llm``。

    :param monkeypatch: pytest.MonkeyPatch
    :type monkeypatch: pytest.MonkeyPatch
    :param llm: 伪 LLM MagicMock（由 _build_structured_llm_mock 构造）
    :type llm: MagicMock
    :return: None
    :rtype: None
    """
    wrapper = MagicMock()
    wrapper.with_request_timeout.return_value.get_client.return_value = llm
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm_client",
        AsyncMock(return_value=wrapper),
    )


@pytest.mark.asyncio
async def test_invoke_json_returns_structured_pydantic_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    provider 走 tool-calling 返回 Pydantic 实例时，_invoke_json 直接透传。
    """
    expected = IntentClassificationResult(items=[MessageIntentItem(msgid="m1", intent="acknowledgment")])
    llm = _build_structured_llm_mock(expected)
    _patch_invoke_json_llm(monkeypatch, llm)
    service = ChatAnalysisReportService(AsyncMock())
    result = await service._invoke_json("sys", "user", IntentClassificationResult)
    assert result is expected


@pytest.mark.asyncio
async def test_invoke_json_text_fallback_strips_fence_and_validates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    provider 退化为字符串 + 围栏时，剥离围栏后走 model_validate_json。
    """
    fenced = '```json\n{"items": [{"msgid": "m1", "intent": "noise"}]}\n```'
    llm = _build_structured_llm_mock(fenced)
    _patch_invoke_json_llm(monkeypatch, llm)
    service = ChatAnalysisReportService(AsyncMock())
    result = await service._invoke_json("sys", "user", IntentClassificationResult)
    assert isinstance(result, IntentClassificationResult)
    assert result.items[0].msgid == "m1"
    assert result.items[0].intent == "noise"


@pytest.mark.asyncio
async def test_invoke_json_falls_back_to_plain_ainvoke_on_structured_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    structured output 抛错（如 DeepSeek 不支持某 response_format）→ 自动降级 plain ainvoke + 围栏兜底。
    """
    fenced = '```json\n{"items": [{"msgid": "m9", "intent": "noise"}]}\n```'
    from openai import BadRequestError

    fake_response = MagicMock(status_code=400, headers={})
    fake_response.json = lambda: {"error": {"message": "unavailable"}}
    fake_response.text = '{"error":{"message":"unavailable"}}'
    structured_err = BadRequestError("response_format unavailable", response=fake_response, body=None)

    llm = _build_structured_llm_mock(
        structured_return=None,
        plain_return=fenced,
        structured_side_effect=structured_err,
    )
    _patch_invoke_json_llm(monkeypatch, llm)
    service = ChatAnalysisReportService(AsyncMock())
    result = await service._invoke_json("sys", "user", IntentClassificationResult)
    assert isinstance(result, IntentClassificationResult)
    assert result.items[0].msgid == "m9"


@pytest.mark.asyncio
async def test_invoke_json_malformed_text_raises_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    两层路径都返回非法 JSON（无法围栏兜底修复）时，Pydantic ValidationError 必须上抛。
    """
    from pydantic import ValidationError

    truncated = '{"items": [{"msgid": "m1", "intent": "acknowledgment'  # 截断
    llm = _build_structured_llm_mock(structured_return=truncated, plain_return=truncated)
    _patch_invoke_json_llm(monkeypatch, llm)
    service = ChatAnalysisReportService(AsyncMock())
    with pytest.raises(ValidationError):
        await service._invoke_json("sys", "user", IntentClassificationResult)


@pytest.mark.asyncio
async def test_invoke_with_retry_retries_transient_then_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    _invoke_with_retry 对非 4xx 异常按抖动退避重试；超过 LLM_MAX_RETRIES 后上抛最后一次异常。
    """
    import app.services.chat_analysis_report as m

    monkeypatch.setattr(m.asyncio, "sleep", AsyncMock(return_value=None))
    service = ChatAnalysisReportService(AsyncMock())

    calls = {"n": 0}

    async def flaky() -> Any:
        calls["n"] += 1
        raise RuntimeError("transient")

    with pytest.raises(RuntimeError, match="transient"):
        await service._invoke_with_retry(flaky)
    assert calls["n"] == m.LLM_MAX_RETRIES + 1


@pytest.mark.asyncio
async def test_invoke_with_retry_does_not_retry_4xx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    _invoke_with_retry 对 4xx（非 429）立即上抛，不重试。
    """
    from openai import APIStatusError

    service = ChatAnalysisReportService(AsyncMock())

    fake_response = MagicMock(status_code=400, headers={})
    fake_response.json = lambda: {"error": {"message": "bad"}}
    fake_response.text = '{"error":{"message":"bad"}}'
    api_err = APIStatusError("bad request", response=fake_response, body=None)

    calls = {"n": 0}

    async def always_400() -> Any:
        calls["n"] += 1
        raise api_err

    with pytest.raises(APIStatusError):
        await service._invoke_with_retry(always_400)
    assert calls["n"] == 1


# ─ 重试递增超时 + 抖动退避 ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_invoke_with_retry_escalating_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    每次重试用 asyncio.wait_for 包裹，超时序列遵循 LLM_PER_ATTEMPT_TIMEOUTS（递增）；
    首次超时、第二次成功 → 返回成功值。
    """
    import app.services.chat_analysis_report as m

    captured_timeouts: List[float] = []

    async def fake_wait_for(coro, timeout):
        captured_timeouts.append(timeout)
        return await coro  # coro_factory 本身决定成败

    monkeypatch.setattr(m.asyncio, "wait_for", fake_wait_for)
    monkeypatch.setattr(m.asyncio, "sleep", AsyncMock(return_value=None))

    service = ChatAnalysisReportService(AsyncMock())
    state = {"n": 0}

    async def coro():
        state["n"] += 1
        if state["n"] == 1:
            raise asyncio.TimeoutError()  # 首次超时
        return "success"

    result = await service._invoke_with_retry(coro)
    assert result == "success"
    assert state["n"] == 2
    # 第一次用 LLM_PER_ATTEMPT_TIMEOUTS[0]，第二次用 [1]
    assert captured_timeouts == [
        m.LLM_PER_ATTEMPT_TIMEOUTS[0],
        m.LLM_PER_ATTEMPT_TIMEOUTS[1],
    ]


@pytest.mark.asyncio
async def test_invoke_with_retry_all_timeouts_uses_escalating_sequence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    连续 3 次都超时 → 上抛 TimeoutError，三次超时序列完整 (60, 90, 120)。
    """
    import app.services.chat_analysis_report as m

    captured_timeouts: List[float] = []

    async def fake_wait_for(coro, timeout):
        captured_timeouts.append(timeout)
        # 模拟 wait_fork 超时：取消 coro 并抛 TimeoutError
        coro.close()
        raise asyncio.TimeoutError()

    monkeypatch.setattr(m.asyncio, "wait_for", fake_wait_for)
    monkeypatch.setattr(m.asyncio, "sleep", AsyncMock(return_value=None))

    service = ChatAnalysisReportService(AsyncMock())

    async def always_timeout() -> Any:
        return "never"

    with pytest.raises(asyncio.TimeoutError):
        await service._invoke_with_retry(always_timeout)
    assert captured_timeouts == list(m.LLM_PER_ATTEMPT_TIMEOUTS)


@pytest.mark.asyncio
async def test_invoke_with_retry_backoff_has_jitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    退避 = base * (attempt+1) + random.uniform(0, 0.5)；mock random.uniform 验证抖动叠加。
    """
    import app.services.chat_analysis_report as m

    sleep_calls: List[float] = []

    async def fake_sleep(seconds):
        sleep_calls.append(seconds)

    monkeypatch.setattr(m.asyncio, "sleep", fake_sleep)

    jitter_values = iter([0.1, 0.3])
    monkeypatch.setattr(m.random, "uniform", lambda _a, _b: next(jitter_values))

    async def fake_wait_for(coro, timeout):
        coro.close()
        raise asyncio.TimeoutError()

    monkeypatch.setattr(m.asyncio, "wait_for", fake_wait_for)

    service = ChatAnalysisReportService(AsyncMock())

    async def always_timeout() -> Any:
        return "never"

    with pytest.raises(asyncio.TimeoutError):
        await service._invoke_with_retry(always_timeout)

    # attempt 0 失败后 sleep = 1.0*1 + 0.1 = 1.1；attempt 1 失败后 sleep = 1.0*2 + 0.3 = 2.3
    assert sleep_calls == [1.1, 2.3]


# ─ _map_invoke 并发与单块失败隔离 ──────────────────────────────────


@pytest.mark.asyncio
async def test_map_invoke_runs_chunks_concurrently_and_preserves_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    _map_invoke 对每个文本块并发调用 _invoke_json，成功结果按输入顺序返回。
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    async def fake_invoke(system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        # 把 chunk 索引嵌进 topic 名以便断言顺序
        return DemandAnalysisResult(topics=[DemandTopic(topic=user_prompt[-1], count=1)])

    service._invoke_json = AsyncMock(side_effect=fake_invoke)
    chunks = ["prompt chunk-0", "prompt chunk-1", "prompt chunk-2"]
    results = await service._map_invoke("DEMAND", DemandAnalysisResult, chunks, "DemandAnalysisResult")
    assert [r.topics[0].topic for r in results] == ["0", "1", "2"]


@pytest.mark.asyncio
async def test_map_invoke_isolates_single_chunk_failure() -> None:
    """
    单块失败时，其他块仍应正常返回；失败块在结果中被丢弃。
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    call_count = {"n": 0}

    async def flaky_invoke(system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        call_count["n"] += 1
        if "fail" in user_prompt:
            raise RuntimeError("simulated provider error")
        return DemandAnalysisResult(topics=[DemandTopic(topic=user_prompt[-1], count=1)])

    service._invoke_json = AsyncMock(side_effect=flaky_invoke)
    chunks = ["chunk-0", "chunk-fail", "chunk-2"]
    sink: List[Dict[str, Any]] = []
    sink_id = logger.add(lambda message: sink.append(message.record), level="WARNING")
    try:
        results = await service._map_invoke("D", DemandAnalysisResult, chunks, "DemandAnalysisResult")
    finally:
        logger.remove(sink_id)

    # 失败块被丢弃，成功块保留顺序
    assert [r.topics[0].topic for r in results] == ["0", "2"]
    # 失败被记录
    assert any("LLM 分块失败" in rec["message"] for rec in sink)
    assert call_count["n"] == 3


# ─ _run_dimension 多块合并 ────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_dimension_merges_list_field_across_chunks() -> None:
    """
    多块 map_reduce 调用应合并各块的 list_field，并对 evidence_message_ids 做全局过滤。
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    # 构造两组消息，msgid 不同
    groups: Groups = [
        (
            "room-1",
            "群一",
            [
                {
                    "msgid": "m1",
                    "sender_type": 3,
                    "content": "咨询A",
                    "msgtime": 1,
                    "from_user": "c1",
                },
                {
                    "msgid": "m2",
                    "sender_type": 3,
                    "content": "咨询B",
                    "msgtime": 2,
                    "from_user": "c2",
                },
            ],
        ),
        (
            "room-2",
            "群二",
            [
                {
                    "msgid": "m3",
                    "sender_type": 3,
                    "content": "咨询C",
                    "msgtime": 3,
                    "from_user": "c3",
                },
            ],
        ),
    ]

    async def fake_invoke(system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        # 让每个 chunk 返回不同 evidence，包含一个非法 msgid 验证过滤
        if "m1" in user_prompt and "m3" not in user_prompt:
            return SentimentAnalysisResult(
                items=[
                    SentimentItem(
                        polarity="positive",
                        content="x",
                        evidence_message_ids=["m1", "BAD"],
                    )
                ],
            )
        return SentimentAnalysisResult(
            items=[SentimentItem(polarity="neutral", content="y", evidence_message_ids=["m3"])],
        )

    service._invoke_json = AsyncMock(side_effect=fake_invoke)
    # 强制切两块
    service._split_transcript = MagicMock(return_value=["chunk-with-m1", "chunk-with-m3"])

    result = await service._run_dimension(groups, "SENT", SentimentAnalysisResult, "items")
    assert len(result.items) == 2
    # 非法 evidence 被剔除
    assert result.items[0].evidence_message_ids == ["m1"]
    assert result.items[1].evidence_message_ids == ["m3"]


# ─ _classify_message_intents 多块合并 ─────────────────────────────


@pytest.mark.asyncio
async def test_classify_message_intents_merges_items_across_chunks() -> None:
    """
    意图分类在多块场景下应合并 items，正确过滤 ack/noise。
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    groups: Groups = [
        (
            "room-1",
            "群一",
            [
                {
                    "msgid": "m1",
                    "sender_type": 3,
                    "content": "好的",
                    "msgtime": 1,
                    "from_user": "c",
                }
            ],
        ),
        (
            "room-2",
            "群二",
            [
                {
                    "msgid": "m2",
                    "sender_type": 3,
                    "content": "哦",
                    "msgtime": 2,
                    "from_user": "c",
                }
            ],
        ),
    ]

    async def fake_invoke(system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        if "m1" in user_prompt:
            return IntentClassificationResult(items=[MessageIntentItem(msgid="m1", intent="acknowledgment")])
        return IntentClassificationResult(items=[MessageIntentItem(msgid="m2", intent="noise")])

    service._invoke_json = AsyncMock(side_effect=fake_invoke)
    service._pack_customer_messages_for_intent = MagicMock(return_value=(["chunk-m1", "chunk-m2"], {"m1", "m2"}))

    excluded = await service._classify_message_intents(groups)
    assert excluded == {"m1", "m2"}


# ─ _analyze_segmentation 多块去重 ─────────────────────────────────


@pytest.mark.asyncio
async def test_analyze_segmentation_dedupes_customers_across_chunks() -> None:
    """
    客户分层在多块场景下，同一 customer_wx_user_id 取首次出现的标签。
    """
    from app.agents.chat_analysis_report.schemas import CustomerSegment

    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    groups: Groups = [
        (
            "room-1",
            "群一",
            [
                {
                    "msgid": "m1",
                    "sender_type": 3,
                    "content": "x",
                    "msgtime": 1,
                    "from_user": "c1",
                }
            ],
        ),
        (
            "room-2",
            "群二",
            [
                {
                    "msgid": "m2",
                    "sender_type": 3,
                    "content": "y",
                    "msgtime": 2,
                    "from_user": "c1",
                }
            ],
        ),
    ]

    async def fake_invoke(system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        if "m1" in user_prompt:
            return CustomerSegmentationResult(
                items=[CustomerSegment(customer_wx_user_id="c1", tag="novice", message_count=1)],
            )
        return CustomerSegmentationResult(
            items=[CustomerSegment(customer_wx_user_id="c1", tag="veteran", message_count=5)],
        )

    service._invoke_json = AsyncMock(side_effect=fake_invoke)
    service._split_transcript = MagicMock(return_value=["chunk-m1", "chunk-m2"])

    result = await service._analyze_segmentation(groups)
    assert len(result.items) == 1
    assert result.items[0].tag == "novice"  # 首次出现保留


# ─ 证据反查来源群/客户（诉求/产品问题）──────────────────────────────


class TestResolveSourceFromEvidence:
    """验证 _resolve_source_from_evidence 从证据消息反查来源（不信任 LLM 预填值）。"""

    @staticmethod
    def _service() -> ChatAnalysisReportService:
        return ChatAnalysisReportService(AsyncMock())

    def test_picks_first_customer_evidence(self) -> None:
        """取第一条 sender_type=3 证据消息的群与发送客户。"""
        groups: Groups = [
            (
                "room-1",
                "VIP群",
                [
                    {
                        "msgid": "m1",
                        "sender_type": 2,
                        "content": "客服回复",
                        "from_user": "staff_a",
                    },
                    {
                        "msgid": "m2",
                        "sender_type": 3,
                        "content": "客户提问",
                        "from_user": "c1",
                    },
                    {
                        "msgid": "m3",
                        "sender_type": 3,
                        "content": "再问",
                        "from_user": "c2",
                    },
                ],
            )
        ]
        item = SimpleNamespace(
            evidence_message_ids=["m1", "m2", "m3"],
            roomid="LLM_GARBAGE",
            room_name="x",
            customer_wx_user_id="LLM_GARBAGE",
            customer_name="x",
        )
        self._service()._resolve_source_from_evidence([item], groups)
        assert item.roomid == "room-1"
        assert item.customer_wx_user_id == "c1"
        # 名称字段被清空，统一交给 _backfill_source_names
        assert item.room_name is None
        assert item.customer_name is None

    def test_no_customer_evidence_blanks_source(self) -> None:
        """证据无客户消息时来源字段置空。"""
        groups: Groups = [("room-1", "群一", [{"msgid": "m1", "sender_type": 2, "from_user": "s"}])]
        item = SimpleNamespace(
            evidence_message_ids=["m1"],
            roomid=None,
            room_name=None,
            customer_wx_user_id=None,
            customer_name=None,
        )
        self._service()._resolve_source_from_evidence([item], groups)
        assert item.roomid is None
        assert item.customer_wx_user_id is None


@pytest.mark.asyncio
async def test_backfill_source_names_uses_repo_lookups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_backfill_source_names 用 RoomRepository / WecomExternalUserRepository 补齐名称。"""
    service = ChatAnalysisReportService(AsyncMock())
    items = [
        SimpleNamespace(roomid="r1", room_name=None, customer_wx_user_id="c1", customer_name=None),
        SimpleNamespace(roomid="r2", room_name=None, customer_wx_user_id="c2", customer_name=None),
    ]

    room_repo = MagicMock()
    room_repo.map_roomid_to_room_name = AsyncMock(return_value={"r1": "VIP群"})
    wecom_repo = MagicMock()
    wecom_repo.batch_get_by_wx_user_ids = AsyncMock(return_value={"c1": SimpleNamespace(name="张三")})
    monkeypatch.setattr("app.services.chat_analysis_report.RoomRepository", lambda _db: room_repo)
    monkeypatch.setattr(
        "app.services.chat_analysis_report.WecomExternalUserRepository",
        lambda _db: wecom_repo,
    )

    await service._backfill_source_names(items)
    assert items[0].room_name == "VIP群"
    assert items[0].customer_name == "张三"
    # 查不到的保持 None
    assert items[1].room_name is None
    assert items[1].customer_name is None


# ─ 绑定组配对口径（数据驱动）────────────────────────────────────


@pytest.mark.asyncio
async def test_map_roomid_to_bound_responders_delegates_to_binding_groups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """配对口径由绑定组仓储数据驱动；room_name 不再影响口径，特殊分组配置不再生效。"""
    from app.repositories.binding_group import ResponderResolution
    from app.services import room_service as rs

    captured: dict = {}

    async def fake_resolve(self: object, roomids: list, time_slot: str) -> dict:
        captured["roomids"] = list(roomids)
        captured["time_slot"] = time_slot
        return {
            "r_exclusive": ResponderResolution(
                responder_wx_user_ids={"wx_a"}, mode="exclusive", responder_staff_ids={1}
            ),
            "r_shared": ResponderResolution(
                responder_wx_user_ids={"wx_b", "wx_c"}, mode="shared", responder_staff_ids={2, 3}
            ),
        }

    monkeypatch.setattr(rs.BindingGroupRepository, "resolve_responders", fake_resolve)

    pairs = [
        ("r_exclusive", "普通群"),
        ("r_shared", "【央厨】值班群"),
        ("r_unbound", "无绑定群"),
    ]
    result = await rs.map_roomid_to_bound_responders(AsyncMock(), pairs, "day")

    # 透传 roomids（保序）与 time_slot；room_name 不再参与口径
    assert captured["roomids"] == ["r_exclusive", "r_shared", "r_unbound"]
    assert captured["time_slot"] == "day"
    assert result["r_exclusive"].responder_wx_user_ids == {"wx_a"}
    assert result["r_exclusive"].mode == "exclusive"
    assert result["r_shared"].mode == "shared"
    # 未命中的群不在结果中
    assert "r_unbound" not in result


# ─ 超时会话 Excel 导出 ────────────────────────────────────────────


def test_build_timeout_xlsx_roundtrip() -> None:
    """build_timeout_xlsx 输出可被 openpyxl 解析，表头/格式化正确。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    from app.services.chat_analysis_export import build_timeout_xlsx

    events = [
        SimpleNamespace(
            room_name="VIP群",
            roomid="r1",
            customer_name="张三",
            customer_wx_user_id="c1",
            question_content="什么时候发货\n换行",
            question_msgtime=1722873600000,  # 2024-08-06 00:00 CST
            responder_type=2,
            staff_name="李四",
            reply_duration_seconds=975,
            bucket="over_30",
            is_timeout=True,
        ),
        SimpleNamespace(
            room_name=None,
            roomid="r2",
            customer_name=None,
            customer_wx_user_id="c2",
            question_content=None,
            question_msgtime=None,
            responder_type=1,
            staff_name=None,
            reply_duration_seconds=None,
            bucket="unanswered",
            is_timeout=None,
        ),
    ]
    xlsx_bytes = build_timeout_xlsx(events)
    # base64 编解码往返
    decoded = base64.b64decode(base64.b64encode(xlsx_bytes).decode("ascii"))
    wb = load_workbook(BytesIO(decoded))
    sheet = wb.active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == ("群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时")
    assert rows[1][0] == "VIP群"
    assert rows[1][2] == "什么时候发货 换行"  # 换行被压扁
    assert rows[1][3] == "08-06 00:00:00"
    assert rows[1][4] == "李四"
    assert rows[1][5] == "16分15秒"
    assert rows[1][6] == "是"
    # 机器人 + 未回复
    assert rows[2][0] == "r2"
    assert rows[2][3] == "-"
    assert rows[2][4] == "机器人"
    assert rows[2][5] == "未回复"
    assert rows[2][6] == "未回复"


def test_build_timeout_xlsx_empty_only_header() -> None:
    """空数据仅输出表头一行。"""
    from openpyxl import load_workbook

    from app.services.chat_analysis_export import build_timeout_xlsx
    from io import BytesIO

    wb = load_workbook(BytesIO(build_timeout_xlsx([])))
    rows = list(wb.active.iter_rows(values_only=True))
    assert len(rows) == 1
    assert rows[0][0] == "群名"


# ─ 员工时效：reply_count 求和 + message_count 时段窗口 ──────────────


class TestStaffTimelinessCounts:
    """验证 reply_count（repo 内求和）与 _compute_staff_message_counts（时段窗口）。"""

    def test_compute_staff_message_counts_slot_window(self) -> None:
        """sender_type=2 且 msgtime 落在 [slot_start_ms, slot_end_ms) 内才计入。"""
        # 窗口 09:00-18:30 CST = [1722873600000-ish]; 用简单整数 ms 控制
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    {
                        "msgid": "a",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 100,
                    },
                    {
                        "msgid": "b",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 150,
                    },
                    {
                        "msgid": "c",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 300,
                    },  # 窗口外
                    {
                        "msgid": "d",
                        "sender_type": 3,
                        "from_user": "wx_c",
                        "msgtime": 120,
                    },  # 非员工
                    {
                        "msgid": "e",
                        "sender_type": 2,
                        "from_user": "wx_b",
                        "msgtime": 180,
                    },
                ],
            )
        ]
        counts = ChatAnalysisReportService._compute_staff_message_counts(groups, 100, 200)
        assert counts == {"wx_a": 2, "wx_b": 1}

    def test_compute_staff_message_counts_missing_uid_skipped(self) -> None:
        """from_user 缺失的员工消息跳过。"""
        groups: Groups = [
            (
                "room-1",
                "群一",
                [{"msgid": "x", "sender_type": 2, "from_user": "", "msgtime": 100}],
            )
        ]
        assert ChatAnalysisReportService._compute_staff_message_counts(groups, 0, 1000) == {}


def test_slot_window_ms_evening_to_midnight() -> None:
    """晚间时段 eh=24 时等价于次日 00:00，不触发 datetime hour=24 异常。"""
    service = ChatAnalysisReportService(AsyncMock())
    start_ms, end_ms = service._slot_window_ms(date(2026, 8, 5), "evening")
    from datetime import datetime as _dt

    start = _dt.fromtimestamp(start_ms / 1000, tz=CST)
    end = _dt.fromtimestamp(end_ms / 1000, tz=CST)
    assert start.strftime("%m-%d %H:%M") == "08-05 18:30"
    assert end.strftime("%m-%d %H:%M") == "08-06 00:00"
    assert end_ms > start_ms


def test_slot_window_ms_night_same_day() -> None:
    """凌晨时段 00:00-09:00 归当天报告：窗口不跨日，左闭右开。"""
    service = ChatAnalysisReportService(AsyncMock())
    start_ms, end_ms = service._slot_window_ms(date(2026, 8, 5), "night")
    from datetime import datetime as _dt

    start = _dt.fromtimestamp(start_ms / 1000, tz=CST)
    end = _dt.fromtimestamp(end_ms / 1000, tz=CST)
    assert start.strftime("%m-%d %H:%M") == "08-05 00:00"
    assert end.strftime("%m-%d %H:%M") == "08-05 09:00"
    assert end_ms > start_ms


def test_time_slots_and_labels_include_night() -> None:
    """时段常量与标签同步包含 night。"""
    assert TIME_SLOTS["night"] == (0, 0, 9, 0)
    assert SLOT_LABELS["night"] == "凌晨(00:00-09:00)"


def test_dedup_bursts_drops_large_run_keeps_small() -> None:
    """连续重复 >= 阈值整段丢弃；小重复保留首条；threshold<=1 不去重。"""
    service = ChatAnalysisReportService(AsyncMock())

    def msg(sender: int, user: str, content: str, t: int) -> Dict[str, Any]:
        return {
            "msgid": f"m{t}",
            "sender_type": sender,
            "from_user": user,
            "content": content,
            "msgtime": t,
            "index": 0,
        }

    messages = [
        msg(3, "c1", "你好", 1),
        msg(3, "c1", "你好", 2),
        msg(3, "c1", "你好", 3),  # burst 3 < 5 → 保留首条
        msg(2, "s1", "spam", 4),
        msg(2, "s1", "spam", 5),
        msg(2, "s1", "spam", 6),
        msg(2, "s1", "spam", 7),
        msg(2, "s1", "spam", 8),  # burst 5 >= 5 → 整段丢弃
        msg(3, "c2", "bye", 9),  # 保留
    ]
    out = service._dedup_bursts(messages, 5)
    assert [m["content"] for m in out] == ["你好", "bye"]

    # threshold <= 1 → 不去重
    assert service._dedup_bursts(messages, 1) == messages


def test_drop_notice_messages_filters_maiqing_marker() -> None:
    """字面包含【麦擎咨询】整条丢弃；括号内带空格的变体/无括号提及不过滤。"""
    service = ChatAnalysisReportService(AsyncMock())

    def msg(mid: str, content: str) -> Dict[str, Any]:
        return {"msgid": mid, "sender_type": 3, "from_user": "c", "content": content, "msgtime": 0, "index": 0}

    messages = [
        msg("1", "【麦擎咨询】广告"),
        msg("2", "【 麦擎咨询 】带空格"),  # 括号内带空格 → 不命中字面标识
        msg("3", "【麦擎咨询】\n换行广告"),  # 字面包含 → 命中
        msg("4", "正常咨询"),
        msg("5", "提到麦擎咨询但无括号"),
    ]
    out = service._drop_notice_messages(messages)
    assert [m["msgid"] for m in out] == ["2", "4", "5"]
