#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: invoker.py
# @Author: 万思磊
# @Date: 2026/8/18
# @Desc: 聊天分析报告 LLM 调用模块 — json_mode 结构化调用 / 瞬态重试 / plain 兜底 + 纠错 /
#        并发 map_reduce / token 用量提取与记录（自 ChatAnalysisReportService 迁出，行为契约见
#        openspec/changes/disable-summary-task-extract-llm-invoker/specs/chat-analysis-llm-invoker）

import asyncio
import json
import random
from dataclasses import dataclass
from time import monotonic
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.agents.chat_analysis_report.prompts import SYSTEM_PROMPT
from app.core.llm_client import get_llm_client
from utils.logger_setup import logger

# 单块 transcript 字符预算：分小块避免单次 LLM 响应超 max_tokens 被截断；多块并发请求
MAX_TRANSCRIPT_CHARS = 12000
# LLM 并发上限：多协程并行发送请求；DeepSeek 限流（429）由重试退避吸收
LLM_CONCURRENCY = 200
# LLM 瞬态错误重试次数（不含首次调用）
LLM_MAX_RETRIES = 2
# 每次重试递增壁钟超时（秒）：首次 600s → 重试 1: 900s → 重试 2: 1200s（基准 60/90/120 的 10 倍）
# 递增理由：LLM 慢但非宕机时给后续尝试更大窗口；长输出（诉求维度）单次生成实测可超 120s，
# 过短超时会在服务端已计费生成时被客户端丢弃，白耗配额
LLM_PER_ATTEMPT_TIMEOUTS: Tuple[int, ...] = (600, 900, 1200)
# 底层 ChatOpenAI 客户端安全网超时（秒）：略高于最大重试超时，仅在 wait_for 失效时兜底
LLM_CLIENT_SAFETY_TIMEOUT = max(LLM_PER_ATTEMPT_TIMEOUTS) + 10
# 重试退避基数（秒）：每次重试按 attempt 倍数递增 + 随机抖动（避免并发重试同步化）
LLM_RETRY_BACKOFF_BASE = 1.0
# 二次纠错重试时回灌提示词的 ValidationError 摘要截断长度（字符）
CORRECTION_ERROR_BUDGET = 500

# JSON 输出格式硬性规则：注入 json_mode system prompt，针对线上大量漏闭合引号/围栏包裹类输出错误
JSON_FORMAT_RULES = (
    "输出格式硬性要求：\n"
    "1. 输出必须且只能是一个合法 JSON 对象，以 { 开始、以 } 结束；\n"
    "2. 禁止 Markdown 代码围栏（```）、禁止任何解释、注释或前后缀文本；\n"
    '3. 所有字符串必须用双引号包裹，字符串内部的双引号必须用 \\" 转义，字符串内禁止裸换行；\n'
    "4. 数值与布尔值不加引号；\n"
    "5. 所有数组 [] 与对象 {} 必须正确闭合，输出结束前逐层检查闭合；\n"
    "6. 严格遵循下方 JSON Schema 的字段名与结构，不得增删字段。"
)


def _build_non_retryable_output_errors() -> Tuple[type, ...]:
    """
    收集"确定性的 LLM 输出/解析错误"异常类型。

    这些错误的共同特征：给定相同 prompt + seed 时模型输出可复现，
    重试只是浪费配额；正确处理是把错误上抛，由外层 invoke_json 的兜底链路
    （plain ainvoke + 二次纠错）切换 prompt 上下文后再试。

    :return: 已导入的可重试规避异常类型元组（导入失败的类型被跳过）
    :rtype: Tuple[type, ...]
    """
    types: List[type] = []
    try:
        from pydantic import ValidationError

        types.append(ValidationError)
    except ImportError:  # pragma: no cover - pydantic 必装
        pass
    types.append(json.JSONDecodeError)
    try:
        from langchain_core.exceptions import OutputParserException

        types.append(OutputParserException)
    except ImportError:  # pragma: no cover - langchain-core 必装
        pass
    return tuple(types)


# 模块加载时构造一次，避免每次重试都 import
_NON_RETRYABLE_OUTPUT_ERRORS: Tuple[type, ...] = _build_non_retryable_output_errors()


@dataclass
class UsageTracker:
    """LLM token 用量累计器（来自 LLM 响应 usage_metadata 的真实计费值，非估算）。"""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def record(self, usage: Dict[str, int]) -> None:
        """
        记录一次调用的用量。

        :param usage: 用量字典（input_tokens/output_tokens/total_tokens，缺失按 0）
        :type usage: Dict[str, int]
        :return: None
        :rtype: None
        """
        self.calls += 1
        self.input_tokens += usage.get("input_tokens", 0) or 0
        self.output_tokens += usage.get("output_tokens", 0) or 0
        self.total_tokens += usage.get("total_tokens", 0) or 0

    def merge(self, other: "UsageTracker") -> None:
        """
        合并另一个累计器（map_invoke 聚合维度用量后并入调用方 tracker）。

        :param other: 另一个 UsageTracker
        :type other: UsageTracker
        :return: None
        :rtype: None
        """
        self.calls += other.calls
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.total_tokens += other.total_tokens


def _extract_usage(raw: Any) -> Dict[str, int]:
    """
    从 raw AIMessage 提取 langchain 标准化的 usage_metadata 用量。

    :param raw: AIMessage（或含 usage_metadata 属性的对象）
    :type raw: Any
    :return: 用量字典；响应不含 usage_metadata 时返回空字典（安全降级不抛错）
    :rtype: Dict[str, int]
    """

    def _non_negative(value: Any) -> int:
        return value if isinstance(value, int) and value > 0 else 0

    usage = getattr(raw, "usage_metadata", None)
    if not isinstance(usage, dict):
        return {}
    return {
        "input_tokens": _non_negative(usage.get("input_tokens")),
        "output_tokens": _non_negative(usage.get("output_tokens")),
        "total_tokens": _non_negative(usage.get("total_tokens")),
    }


def _record_usage(usage: Dict[str, int], label: str, usage_tracker: Optional[UsageTracker]) -> None:
    """
    输出逐调用用量日志并写入调用方累计器。

    :param usage: 用量字典
    :type usage: Dict[str, int]
    :param label: 用量标签（维度/模型名）
    :type label: str
    :param usage_tracker: 调用方累计器，None 时仅打日志
    :type usage_tracker: Optional[UsageTracker]
    :return: None
    :rtype: None
    """
    logger.info(
        "LLM 调用用量 label={} input_tokens={} output_tokens={} total_tokens={}",
        label,
        usage.get("input_tokens", 0),
        usage.get("output_tokens", 0),
        usage.get("total_tokens", 0),
    )
    if usage_tracker is not None:
        usage_tracker.record(usage)


def strip_code_fence(content: str) -> str:
    """
    剥离单个外层 Markdown 代码围栏（无语言标签或 json/JSON 标签）。

    :param content: LLM 原始返回内容
    :type content: str
    :return: 围栏内部文本；非围栏结构原样返回
    :rtype: str
    """
    text = content.strip()
    if not text.startswith("```"):
        return content
    lines = text.splitlines()
    if len(lines) < 2:
        return content
    if lines[0].strip().lower() not in ("```", "```json"):
        return content
    if not lines[-1].strip().startswith("```"):
        return content
    return "\n".join(lines[1:-1])


def build_json_mode_system_prompt(system_prompt: str, payload_model: type) -> str:
    """
    在原 system prompt 末尾追加 JSON 格式硬性规则与目标 JSON Schema 文本。

    DeepSeek / OpenAI 的 json_mode 仅约束"输出是合法 JSON"，不读 tools；
    需要在 prompt 中显式告知模型目标结构与逐条格式规则。

    :param system_prompt: 原始 system prompt
    :type system_prompt: str
    :param payload_model: Pydantic 模型类
    :type payload_model: type
    :return: 拼接了格式规则与 schema 文本的 system prompt
    :rtype: str
    """
    schema_text = json.dumps(payload_model.model_json_schema(), ensure_ascii=False, sort_keys=True)
    return (
        f"{system_prompt}\n\n"
        f"{JSON_FORMAT_RULES}\n\n"
        f"必须输出符合以下 JSON Schema 的纯 JSON 对象（json_mode），"
        f"不要 Markdown、不要解释、不要围栏：\n{schema_text}"
    )


def split_transcript(text: str) -> List[str]:
    """
    用 RecursiveCharacterTextSplitter 把超长 transcript 切成 MAX_TRANSCRIPT_CHARS 内的文本块。
    单群消息超长时也能按行/空行继续细分，避免单次 LLM 响应超 max_tokens 被截断。

    :param text: 完整多群 transcript（或客户消息文本）
    :type text: str
    :return: 文本块列表（顺序与原文一致）
    :rtype: List[str]
    """
    if len(text) <= MAX_TRANSCRIPT_CHARS:
        return [text]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=MAX_TRANSCRIPT_CHARS,
        chunk_overlap=0,
        separators=["\n\n", "\n", " ", ""],
    )
    return splitter.split_text(text)


async def invoke_with_retry(coro_factory: Any) -> Any:
    """
    带重试的协程执行器。

    重试策略：
    - ``asyncio.TimeoutError`` / 网络 / 5xx / 429 → 可重试，按递增超时 + 抖动退避重试 ``LLM_MAX_RETRIES`` 次
    - ``APIStatusError`` 4xx（非 429）→ 不可恢复，立即上抛
    - ``_NON_RETRYABLE_OUTPUT_ERRORS``（``OutputParserException`` / ``ValidationError`` /
      ``JSONDecodeError``）→ **确定性输出错误**，同 prompt 重试必复现，立即上抛；
      由外层 ``invoke_json`` 的 plain ainvoke + 二次纠错链路切换上下文后重试
    - 其它未知 ``Exception`` → 按可重试处理（保守策略，避免漏掉新型瞬态错误）

    每次重试的超时由 ``LLM_PER_ATTEMPT_TIMEOUTS`` 控制（首次 600s → 重试 1: 900s → 重试 2: 1200s），
    用 ``asyncio.wait_for`` 强制；底层客户端 ``request_timeout`` 仅作安全网。

    :param coro_factory: 无参函数，每次调用返回新协程
    :type coro_factory: Any
    :return: 协程返回值
    :rtype: Any
    """
    try:
        from openai import APIStatusError
    except ImportError:  # pragma: no cover - openai 必装
        APIStatusError = Exception  # type: ignore

    last_exc: Optional[Exception] = None
    for attempt in range(LLM_MAX_RETRIES + 1):
        timeout = LLM_PER_ATTEMPT_TIMEOUTS[min(attempt, len(LLM_PER_ATTEMPT_TIMEOUTS) - 1)]
        try:
            return await asyncio.wait_for(coro_factory(), timeout=timeout)
        except _NON_RETRYABLE_OUTPUT_ERRORS:
            # 确定性输出错误（JSON/Pydantic 解析失败）：同 prompt 重试必复现，直接上抛
            # 由外层 invoke_json 的兜底链路（plain ainvoke + 二次纠错）切换上下文重试
            raise
        except asyncio.TimeoutError as exc:
            # wait_for 超时 = 本次尝试的壁钟超时，按可重试处理
            last_exc = exc
        except APIStatusError as exc:
            status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status", None)
            if isinstance(status, int) and 400 <= status < 500 and status != 429:
                # 4xx (非 429) 不可重试
                raise
            last_exc = exc
        except Exception as exc:
            last_exc = exc
        if attempt < LLM_MAX_RETRIES:
            # 抖动退避：base * (attempt+1) + random(0, 0.5)，避免高并发同时重试同步化
            backoff = LLM_RETRY_BACKOFF_BASE * (attempt + 1) + random.uniform(0, 0.5)
            await asyncio.sleep(backoff)
            logger.warning(
                "LLM 调用失败，重试 attempt={}/{} next_timeout={}s: error_type={} error={}",
                attempt + 1,
                LLM_MAX_RETRIES,
                LLM_PER_ATTEMPT_TIMEOUTS[min(attempt + 1, len(LLM_PER_ATTEMPT_TIMEOUTS) - 1)],
                type(last_exc).__name__,
                str(last_exc),
            )
        else:
            assert last_exc is not None  # noqa: S101 - for type checker
            raise last_exc


async def invoke_json(
    system_prompt: str,
    user_prompt: str,
    payload_model: type,
    usage_label: Optional[str] = None,
    usage_tracker: Optional[UsageTracker] = None,
) -> Any:
    """
    调用 LLM 并按 payload_model 返回结构化结果。三层兜底：
    1. with_structured_output(method='json_mode', include_raw=True) — DeepSeek json_mode
       （response_format=json_object），不发送 tools/tool_choice，规避 thinking mode 不兼容；
       schema 与逐条 JSON 格式规则注入 system prompt；include_raw 保留 raw AIMessage 用于提取真实 token 用量
    2. json_mode 不可用或解析失败 → 降级为 plain ainvoke + 围栏归一化 + Pydantic；
       若 Pydantic 校验失败，触发 1 次纠错重试（把上次 ValidationError 摘要回灌提示词）
    3. 瞬态错误（限流/超时/5xx）由 invoke_with_retry 按递增超时 + 抖动退避重试 LLM_MAX_RETRIES 次

    :param system_prompt: 系统提示词
    :type system_prompt: str
    :param user_prompt: 用户提示词（含 transcript）
    :type user_prompt: str
    :param payload_model: 期望的 Pydantic 模型
    :type payload_model: type
    :param usage_label: 用量日志标签，缺省取 payload_model 名
    :type usage_label: Optional[str]
    :param usage_tracker: 用量累计器，None 时仅打逐调用日志
    :type usage_tracker: Optional[UsageTracker]
    :return: payload_model 实例
    :rtype: Any
    """
    label = usage_label or payload_model.__name__
    json_system_prompt = build_json_mode_system_prompt(system_prompt, payload_model)
    messages = [
        SystemMessage(content=json_system_prompt),
        HumanMessage(content=user_prompt),
    ]
    # 局部上调 request_timeout 作为底层安全网（仅作用于本次调用）：
    # 实际单次超时由 invoke_with_retry 的 asyncio.wait_for 控制（递增 600/900/1200s），
    # 客户端超时（=max+10s）只在 wait_for 失效时兜底。
    # 通过 with_request_timeout 获取独立超时的 LLMClient 单例（禁用 .bind(request_timeout=...)）。
    llm = (await get_llm_client()).with_request_timeout(LLM_CLIENT_SAFETY_TIMEOUT).get_client()
    # 第 1 层：json_mode 结构化输出（不带 tools/tool_choice；include_raw 提取真实用量）
    try:
        structured = llm.with_structured_output(payload_model, method="json_mode", include_raw=True)
        container = await invoke_with_retry(lambda: structured.ainvoke(messages))
        if isinstance(container, dict):
            # include_raw 返回 {"raw": AIMessage, "parsed": ..., "parsing_error": ...}
            parsing_error = container.get("parsing_error")
            if parsing_error is not None:
                # 解析失败按原语义抛出（触发下方 plain ainvoke 降级），而非静默返回空结果
                raise parsing_error
            parsed = container.get("parsed")
            usage = _extract_usage(container.get("raw"))
            if isinstance(parsed, payload_model):
                _record_usage(usage, label, usage_tracker)
                return parsed
            # provider 未走 json_mode → 走围栏兜底 + Pydantic 校验
            content = parsed if isinstance(parsed, str) else json.dumps(parsed, ensure_ascii=False)
            result = payload_model.model_validate_json(strip_code_fence(content))
            _record_usage(usage, label, usage_tracker)
            return result
        # container 非预期类型（非 include_raw 链路）：按实例透传 / 围栏兜底处理
        if isinstance(container, payload_model):
            return container
        content = container if isinstance(container, str) else json.dumps(container, ensure_ascii=False)
        return payload_model.model_validate_json(strip_code_fence(content))
    except Exception as structured_exc:
        logger.opt(exception=True).warning(
            "json_mode 结构化输出失败，降级为 plain ainvoke + 围栏兜底: error_type={} error={}",
            type(structured_exc).__name__,
            str(structured_exc),
        )
    # 第 2 层：plain ainvoke + 围栏归一化 + Pydantic；校验失败触发纠错重试 1 次
    return await _plain_ainvoke_with_correction(
        llm, messages, payload_model, usage_label=label, usage_tracker=usage_tracker
    )


async def _plain_ainvoke_with_correction(
    llm: Any,
    messages: List[Any],
    payload_model: type,
    usage_label: Optional[str] = None,
    usage_tracker: Optional[UsageTracker] = None,
) -> Any:
    """
    第 2 层兜底：plain ainvoke → 围栏归一化 → Pydantic 校验。
    校验失败时把 ValidationError 摘要回灌提示词，再做 1 次纠错重试。

    纠错重试固定 1 次，不与 invoke_with_retry 的瞬态错误重试叠加
    （纠错重试内部仍走 invoke_with_retry，享受瞬态退避）。

    :param llm: ChatOpenAI 客户端
    :type llm: Any
    :param messages: 原始消息列表
    :type messages: List[Any]
    :param payload_model: 期望的 Pydantic 模型
    :type payload_model: type
    :param usage_label: 用量日志标签，缺省取 payload_model 名
    :type usage_label: Optional[str]
    :param usage_tracker: 用量累计器
    :type usage_tracker: Optional[UsageTracker]
    :return: payload_model 实例
    :rtype: Any
    """
    label = usage_label or payload_model.__name__
    response = await invoke_with_retry(lambda: llm.ainvoke(messages))
    _record_usage(_extract_usage(response), label, usage_tracker)
    content = (
        response.content if isinstance(response.content, str) else json.dumps(response.content, ensure_ascii=False)
    )
    try:
        return payload_model.model_validate_json(strip_code_fence(content))
    except Exception as first_exc:
        logger.opt(exception=True).warning(
            "plain ainvoke 兜底解析失败 payload_model={} content_head={!r}，触发纠错重试",
            payload_model.__name__,
            content[:200],
        )
        try:
            response2 = await _corrective_reinvoke(llm, messages, payload_model, first_exc)
        except Exception:
            # 纠错调用本身失败（瞬态重试耗尽/网络等）→ 抛首次校验异常，保留可定位信息
            logger.opt(exception=True).warning("纠错重试调用本身失败 payload_model={}", payload_model.__name__)
            raise first_exc
        _record_usage(_extract_usage(response2), label, usage_tracker)
        content2 = (
            response2.content
            if isinstance(response2.content, str)
            else json.dumps(response2.content, ensure_ascii=False)
        )
        try:
            validated = payload_model.model_validate_json(strip_code_fence(content2))
            logger.info(
                "纠错重试成功 payload_model={} content_head={!r}",
                payload_model.__name__,
                content2[:200],
            )
            return validated
        except Exception as second_exc:
            logger.opt(exception=True).warning(
                "纠错重试解析仍失败 payload_model={} content_head={!r}",
                payload_model.__name__,
                content2[:200],
            )
            raise second_exc


async def _corrective_reinvoke(
    llm: Any,
    messages: List[Any],
    payload_model: type,
    validation_error: Exception,
) -> Any:
    """
    把上次 ValidationError 摘要回灌提示词，调用 1 次 plain ainvoke。
    仅触发 1 次（由调用方 _plain_ainvoke_with_correction 控制），不递归。

    :param llm: ChatOpenAI 客户端
    :type llm: Any
    :param messages: 原始消息列表
    :type messages: List[Any]
    :param payload_model: 期望的 Pydantic 模型
    :type payload_model: type
    :param validation_error: 上一次的 Pydantic ValidationError
    :type validation_error: Exception
    :return: LLM 响应（AIMessage）
    :rtype: Any
    """
    err_summary = str(validation_error)
    if len(err_summary) > CORRECTION_ERROR_BUDGET:
        err_summary = err_summary[:CORRECTION_ERROR_BUDGET]
    correction_msg = HumanMessage(
        content=(
            f"上次返回的 JSON 校验失败，错误摘要：{err_summary}\n"
            f"请严格按目标 JSON Schema 重新输出纯 JSON 对象"
            f"（目标类型：{payload_model.__name__}），不要 Markdown、不要解释、不要围栏。"
        )
    )
    new_messages = list(messages) + [correction_msg]
    return await invoke_with_retry(lambda: llm.ainvoke(new_messages))


async def map_invoke(
    prompt: str,
    model: type,
    chunks_text: List[str],
    dimension_label: str,
    report_date: Any = None,
    time_slot: Optional[str] = None,
    usage_tracker: Optional[UsageTracker] = None,
) -> List[Any]:
    """
    map_reduce 文档链的 map 阶段：对每个文本块并发调用 invoke_json（with_structured_output）。
    单块失败记录日志后丢弃，不影响其他块；asyncio.gather 保证任一异常不阻断其他块。
    完成后输出该维度的 token 用量聚合日志，并并入调用方累计器。

    :param prompt: 业务 prompt（与 SYSTEM_PROMPT 拼接）
    :type prompt: str
    :param model: 期望的 Pydantic 模型
    :type model: type
    :param chunks_text: 文本块列表
    :type chunks_text: List[str]
    :param dimension_label: 维度标签，用于日志与用量聚合
    :type dimension_label: str
    :param report_date: 报告日期（仅用于日志展示）
    :type report_date: Any
    :param time_slot: 时段（仅用于日志展示）
    :type time_slot: Optional[str]
    :param usage_tracker: 报告级用量累计器，维度聚合后并入
    :type usage_tracker: Optional[UsageTracker]
    :return: 成功的 payload_model 实例列表（顺序与输入一致）
    :rtype: List[Any]
    """
    semaphore = asyncio.Semaphore(LLM_CONCURRENCY)
    dim_tracker = UsageTracker()

    async def call_one(idx: int, chunk_text: str) -> Tuple[int, Optional[Any]]:
        started_at = monotonic()
        async with semaphore:
            try:
                r = await invoke_json(
                    SYSTEM_PROMPT,
                    f"{prompt}\n\n{chunk_text}",
                    model,
                    usage_label=dimension_label,
                    usage_tracker=dim_tracker,
                )
                logger.info(
                    "LLM 分块完成 date={} slot={} dimension={} chunk={}/{} input_chars={} elapsed_seconds={:.3f}",
                    report_date,
                    time_slot,
                    dimension_label,
                    idx + 1,
                    len(chunks_text),
                    len(chunk_text),
                    monotonic() - started_at,
                )
                return idx, r
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "LLM 分块失败 date={} slot={} dimension={} chunk={}/{} input_chars={} elapsed_seconds={:.3f} error_type={} error={}",
                    report_date,
                    time_slot,
                    dimension_label,
                    idx + 1,
                    len(chunks_text),
                    len(chunk_text),
                    monotonic() - started_at,
                    type(exc).__name__,
                    str(exc),
                )
                return idx, None

    pairs = await asyncio.gather(*(call_one(i, c) for i, c in enumerate(chunks_text)))
    logger.info(
        "LLM 用量聚合 dimension={} calls={} input_tokens={} output_tokens={} total_tokens={}",
        dimension_label,
        dim_tracker.calls,
        dim_tracker.input_tokens,
        dim_tracker.output_tokens,
        dim_tracker.total_tokens,
    )
    if usage_tracker is not None:
        usage_tracker.merge(dim_tracker)
    return [r for _, r in pairs if r is not None]
