#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告编排服务 — 意图分类过滤 + 配对落库 + 6 维 LLM 分析 + 行为聚合

import asyncio
import hashlib
import json
import random
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from typing import Any, Dict, List, Optional, Set, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.chat_analysis_report.prompts import (
    CONSOLIDATION_PROMPT,
    DEMAND_PROMPT,
    INTENT_CLASSIFY_PROMPT,
    PRODUCT_ISSUES_PROMPT,
    PROMPT_VERSION,
    RISK_PROMPT,
    SEGMENTATION_PROMPT,
    SENTIMENT_PROMPT,
    SERVICE_QUALITY_PROMPT,
    SYSTEM_PROMPT,
)
from app.agents.chat_analysis_report.schemas import (
    CustomerSegment,
    CustomerSegmentationResult,
    DemandAnalysisResult,
    DemandTopic,
    IntentClassificationResult,
    ProductIssue,
    ProductIssuesResult,
    RiskAnalysisResult,
    SentimentAnalysisResult,
    ServiceQualityResult,
)
from app.agents.llm import get_llm
from app.core.config import settings
from app.core.llm_client import get_llm_client
from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.binding_group import ResponderResolution
from app.repositories.chat_analysis_report import (
    ChatAnalysisReportRepository,
    DEFAULT_TOP_N,
)
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.department import DepartmentRepository
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.repositories.wecom_user import WecomExternalUserRepository
from app.services.attribution_strategy import (
    AttributionEvent,
    AttributionStrategyFactory,
    MODE_EXCLUSIVE,
    MODE_SHARED,
)
from app.services.chat_analysis_pairing import PairingEvent, ReplyPairingService
from app.services.message_filters import drop_notice_messages, is_notice_message
from app.services.room_service import map_roomid_to_bound_responders
from app.services.timeout_specification import TimeoutSpecification

# 企微推送暂未启用，保留 import 以便快速恢复（取消 process_date 内注释即可）
from app.services.wecom_notify_service import send_report_markdown  # noqa: F401
from utils.logger_setup import logger

MAX_RETRY_COUNT = 3
# 单块 transcript 字符预算：分小块避免单次 LLM 响应超 max_tokens 被截断；多块并发请求
MAX_TRANSCRIPT_CHARS = 12000
# LLM 并发上限：避免 DeepSeek 限流；map_reduce 各 chunk 并发调用
LLM_CONCURRENCY = 50
# LLM 瞬态错误重试次数（不含首次调用）
LLM_MAX_RETRIES = 2
# 每次重试递增壁钟超时（秒）：首次 60s → 重试 1: 90s → 重试 2: 120s
# 递增理由：LLM 慢但非宕机时给后续尝试更大窗口，避免「相同超时反复失败」的无效重试
LLM_PER_ATTEMPT_TIMEOUTS: Tuple[int, ...] = (60, 90, 120)
# 底层 ChatOpenAI 客户端安全网超时（秒）：略高于最大重试超时，仅在 wait_for 失效时兜底
LLM_CLIENT_SAFETY_TIMEOUT = max(LLM_PER_ATTEMPT_TIMEOUTS) + 10
# 重试退避基数（秒）：每次重试按 attempt 倍数递增 + 随机抖动（避免并发重试同步化）
LLM_RETRY_BACKOFF_BASE = 1.0
# 二次纠错重试时回灌提示词的 ValidationError 摘要截断长度（字符）
CORRECTION_ERROR_BUDGET = 500
# 意图分类单 chunk 最多容纳的客户消息条数。
# 按消息条数（而非字符数）切分：意图分类输出复杂度随条数线性增长，
# 每块 ≤50 条可把单次 LLM 输出控制在 ~5KB，显著降低 DeepSeek json_mode
# 在长输出下漏闭合引号的概率（线上已观测到 100+ 条/块时偶发 JSONDecodeError）。
INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK = 50


def _build_non_retryable_output_errors() -> Tuple[type, ...]:
    """
    收集"确定性的 LLM 输出/解析错误"异常类型。

    这些错误的共同特征：给定相同 prompt + seed 时模型输出可复现，
    重试只是浪费配额；正确处理是把错误上抛，由外层 _invoke_json 的兜底链路
    （plain ainvoke + 二次纠错）切换 prompt 上下文后再试。

    :return: 已导入的可重试规避异常类型元组（导入失败的类型被跳过）
    :rtype: Tuple[type, ...]
    """
    types: List[type] = []
    try:
        from pydantic import ValidationError

        types.append(ValidationError)
    except ImportError:  # pragma: no cover
        pass
    types.append(json.JSONDecodeError)
    try:
        from langchain_core.exceptions import OutputParserException

        types.append(OutputParserException)
    except ImportError:  # pragma: no cover
        pass
    return tuple(types)


# 模块加载时构造一次，避免每次重试都 import
_NON_RETRYABLE_OUTPUT_ERRORS: Tuple[type, ...] = _build_non_retryable_output_errors()
CST = timezone(timedelta(hours=8))

# 时段定义：day=09:00-18:30，evening=18:30-24:00，night=00:00-09:00（上海时区，消息归当天报告）
TIME_SLOTS: Dict[str, Tuple[int, int, int, int]] = {
    "day": (9, 0, 18, 30),
    "evening": (18, 30, 24, 0),
    "night": (0, 0, 9, 0),
}
SLOT_LABELS: Dict[str, str] = {
    "day": "白天(09:00-18:30)",
    "evening": "晚间(18:30-24:00)",
    "night": "凌晨(00:00-09:00)",
}


# 发言时段分桶（上海时区小时）
def _time_slot(hour: int) -> str:
    if 6 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 24:
        return "evening"
    return "night"


class ChatAnalysisReportService:
    """聊天分析报告编排：意图分类过滤、配对落库、6 维 LLM 分析、行为聚合。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ChatAnalysisReportRepository(db)
        self.pairing = ReplyPairingService()
        self._report_date: Optional[date] = None
        self._time_slot: Optional[str] = None

    # ---------------- 源数据 ----------------

    async def _load_group_records(self, report_date: date) -> List[Any]:
        """加载某日采集成功的全部群日记录（走 ChatRecordRepository）。"""
        return await ChatRecordRepository(self.db).list_completed_by_date(report_date)

    def normalize_messages(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """规范化并稳定排序源消息。"""
        normalized: List[Dict[str, Any]] = []
        for index, message in enumerate(messages):
            msgid = str(message.get("msgid") or "")
            content = message.get("content") or ("【图片】" if message.get("msgtype") == "image" else "")
            if not msgid:
                continue
            normalized.append(
                {
                    "msgid": msgid,
                    "from_user": message.get("from_user") or "",
                    "from_user_name": message.get("from_user_name"),
                    "sender_type": message.get("sender_type", 0),
                    "msgtype": message.get("msgtype", ""),
                    "content": content,
                    "msgtime": message.get("msgtime", 0),
                    "index": index,
                }
            )
        return sorted(normalized, key=lambda item: (item["msgtime"], item["msgid"], item["index"]))

    @staticmethod
    def _dedup_bursts(messages: List[Dict[str, Any]], threshold: int) -> List[Dict[str, Any]]:
        """
        丢弃连续重复消息爆发：同一 (sender_type, from_user, content) 连续重复 ``threshold`` 条及以上则整段丢弃（噪声/刷屏）；否则仅保留首条。

        :param messages: 已按时间稳定排序的消息列表
        :type messages: List[Dict[str, Any]]
        :param threshold: 连续重复爆发阈值（<=1 时不去重）
        :type threshold: int
        :return: 去重后的消息列表（保持原顺序）
        :rtype: List[Dict[str, Any]]
        """
        if threshold <= 1 or not messages:
            return list(messages)

        def key(item: Dict[str, Any]) -> Tuple[int, str, str]:
            return (
                int(item.get("sender_type") or 0),
                str(item.get("from_user") or ""),
                str(item.get("content") or ""),
            )

        result: List[Dict[str, Any]] = []
        i = 0
        n = len(messages)
        while i < n:
            j = i + 1
            while j < n and key(messages[j]) == key(messages[i]):
                j += 1
            if j - i < threshold:
                result.append(messages[i])  # 小重复：保留首条
            # >= threshold：整段丢弃
            i = j
        return result

    @staticmethod
    def _is_notice_message(content: Any) -> bool:
        """
        检测消息是否含【麦擎咨询】通知/广告标识（委托共享过滤器 message_filters）。

        :param content: 消息文本
        :type content: Any
        :return: 命中标识返回 True
        :rtype: bool
        """
        return is_notice_message(content)

    @staticmethod
    def _drop_notice_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        丢弃含【麦擎咨询】通知标识的消息（委托共享过滤器 message_filters）。

        :param messages: 消息列表
        :type messages: List[Dict[str, Any]]
        :return: 过滤后的消息列表
        :rtype: List[Dict[str, Any]]
        """
        return drop_notice_messages(messages)

    def source_fingerprint(self, groups: List[Tuple[str, List[Dict[str, Any]]]]) -> str:
        """基于 (roomid, messages) 列表计算稳定 SHA-256 指纹。"""
        payload = json.dumps(
            [{"roomid": roomid, "messages": msgs} for roomid, msgs in groups],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # ---------------- LLM 基础 ----------------

    @staticmethod
    def _strip_code_fence(content: str) -> str:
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

    async def _invoke_with_retry(self, coro_factory: Any) -> Any:
        """
        带重试的协程执行器。

        重试策略：
        - ``asyncio.TimeoutError`` / 网络 / 5xx / 429 → 可重试，按递增超时 + 抖动退避重试 ``LLM_MAX_RETRIES`` 次
        - ``APIStatusError`` 4xx（非 429）→ 不可恢复，立即上抛
        - ``_NON_RETRYABLE_OUTPUT_ERRORS``（``OutputParserException`` / ``ValidationError`` /
          ``JSONDecodeError``）→ **确定性输出错误**，同 prompt 重试必复现，立即上抛；
          由外层 ``_invoke_json`` 的 plain ainvoke + 二次纠错链路切换上下文后重试
        - 其它未知 ``Exception`` → 按可重试处理（保守策略，避免漏掉新型瞬态错误）

        每次重试的超时由 ``LLM_PER_ATTEMPT_TIMEOUTS`` 控制（首次 60s → 重试 1: 90s → 重试 2: 120s），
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
                # 由外层 _invoke_json 的兜底链路（plain ainvoke + 二次纠错）切换上下文重试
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
                # 抖动退避：base * (attempt+1) + random(0, 0.5)，避免 50 并发同时重试同步化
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

    async def _invoke_json(self, system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        """
        调用 LLM 并按 payload_model 返回结构化结果。三层兜底：
        1. with_structured_output(method='json_mode') — DeepSeek json_mode（response_format=json_object），
           不发送 tools/tool_choice，规避 thinking mode 不兼容；schema 文本注入 system prompt
        2. json_mode 不可用或解析失败 → 降级为 plain ainvoke + 围栏归一化 + Pydantic；
           若 Pydantic 校验失败，触发 1 次纠错重试（把上次 ValidationError 摘要回灌提示词）
        3. 瞬态错误（限流/超时/5xx）由 _invoke_with_retry 按递增超时 + 抖动退避重试 LLM_MAX_RETRIES 次

        :param system_prompt: 系统提示词
        :type system_prompt: str
        :param user_prompt: 用户提示词（含 transcript）
        :type user_prompt: str
        :param payload_model: 期望的 Pydantic 模型
        :type payload_model: type
        :return: payload_model 实例
        :rtype: Any
        """
        json_system_prompt = self._build_json_mode_system_prompt(system_prompt, payload_model)
        messages = [
            SystemMessage(content=json_system_prompt),
            HumanMessage(content=user_prompt),
        ]
        # 局部上调 request_timeout 作为底层安全网（仅作用于本次调用）：
        # 实际单次超时由 _invoke_with_retry 的 asyncio.wait_for 控制（递增 60/90/120s），
        # 客户端超时（=max+10s）只在 wait_for 失效时兜底。
        # 通过 with_request_timeout 获取独立超时的 LLMClient 单例（禁用 .bind(request_timeout=...)）。
        llm = (await get_llm_client()).with_request_timeout(LLM_CLIENT_SAFETY_TIMEOUT).get_client()
        # 第 1 层：json_mode 结构化输出（不带 tools/tool_choice）
        try:
            structured = llm.with_structured_output(payload_model, method="json_mode")
            result = await self._invoke_with_retry(lambda: structured.ainvoke(messages))
            if isinstance(result, payload_model):
                return result
            # provider 未走 json_mode → 走围栏兜底 + Pydantic 校验
            content = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
            return payload_model.model_validate_json(self._strip_code_fence(content))
        except Exception as structured_exc:
            logger.opt(exception=True).warning(
                "json_mode 结构化输出失败，降级为 plain ainvoke + 围栏兜底: error_type={} error={}",
                type(structured_exc).__name__,
                str(structured_exc),
            )
        # 第 2 层：plain ainvoke + 围栏归一化 + Pydantic；校验失败触发纠错重试 1 次
        return await self._plain_ainvoke_with_correction(llm, messages, payload_model)

    @staticmethod
    def _build_json_mode_system_prompt(system_prompt: str, payload_model: type) -> str:
        """
        在原 system prompt 末尾追加目标 JSON Schema 文本与中文强约束。

        DeepSeek / OpenAI 的 json_mode 仅约束"输出是合法 JSON"，不读 tools；
        需要在 prompt 中显式告知模型目标结构。

        :param system_prompt: 原始 system prompt
        :type system_prompt: str
        :param payload_model: Pydantic 模型类
        :type payload_model: type
        :return: 拼接了 schema 文本的 system prompt
        :rtype: str
        """
        schema_text = json.dumps(payload_model.model_json_schema(), ensure_ascii=False, sort_keys=True)
        return (
            f"{system_prompt}\n\n"
            f"必须输出符合以下 JSON Schema 的纯 JSON 对象（json_mode），"
            f"不要 Markdown、不要解释、不要围栏：\n{schema_text}"
        )

    async def _plain_ainvoke_with_correction(self, llm: Any, messages: List[Any], payload_model: type) -> Any:
        """
        第 2 层兜底：plain ainvoke → 围栏归一化 → Pydantic 校验。
        校验失败时把 ValidationError 摘要回灌提示词，再做 1 次纠错重试。

        纠错重试固定 1 次，不与 _invoke_with_retry 的瞬态错误重试叠加
        （纠错重试内部仍走 _invoke_with_retry，享受瞬态退避）。

        :param llm: ChatOpenAI 客户端
        :type llm: Any
        :param messages: 原始消息列表
        :type messages: List[Any]
        :param payload_model: 期望的 Pydantic 模型
        :type payload_model: type
        :return: payload_model 实例
        :rtype: Any
        """
        response = await self._invoke_with_retry(lambda: llm.ainvoke(messages))
        content = (
            response.content if isinstance(response.content, str) else json.dumps(response.content, ensure_ascii=False)
        )
        try:
            return payload_model.model_validate_json(self._strip_code_fence(content))
        except Exception as first_exc:
            logger.opt(exception=True).warning(
                "plain ainvoke 兜底解析失败 payload_model={} content_head={!r}，触发纠错重试",
                payload_model.__name__,
                content[:200],
            )
            try:
                response2 = await self._corrective_reinvoke(llm, messages, payload_model, first_exc)
            except Exception:
                # 纠错调用本身失败（瞬态重试耗尽/网络等）→ 抛首次校验异常，保留可定位信息
                logger.opt(exception=True).warning("纠错重试调用本身失败 payload_model={}", payload_model.__name__)
                raise first_exc
            content2 = (
                response2.content
                if isinstance(response2.content, str)
                else json.dumps(response2.content, ensure_ascii=False)
            )
            try:
                validated = payload_model.model_validate_json(self._strip_code_fence(content2))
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
        self,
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
        return await self._invoke_with_retry(lambda: llm.ainvoke(new_messages))

    def _filter_evidence(self, items: List[Any], valid_ids: set) -> List[Any]:
        """移除没有真实证据的条目（就地修改 evidence_message_ids）。"""
        result = []
        for item in items:
            ids = [i for i in getattr(item, "evidence_message_ids", []) if i in valid_ids]
            item.evidence_message_ids = ids
            if ids:
                result.append(item)
        return result

    def _format_multi_group_transcript(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> Tuple[str, set]:
        """渲染多群合并 transcript（带群分隔标记），返回 (text, 全部合法 msgid 集合)。"""
        lines: List[str] = []
        valid: set = set()
        for roomid, room_name, msgs in groups:
            if not msgs:
                continue
            lines.append(f"===== 群: {room_name or roomid} ({roomid}) =====")
            for item in msgs:
                valid.add(item["msgid"])
                lines.append(
                    f"[{item['msgid']}] {item['msgtime']} "
                    f"{item.get('from_user_name') or item.get('from_user') or '未知'}"
                    f"({item['sender_type']}): {item['content']}"
                )
            lines.append("")
        return "\n".join(lines), valid

    def _split_transcript(self, text: str) -> List[str]:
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

    async def _map_invoke(
        self,
        prompt: str,
        model: type,
        chunks_text: List[str],
        dimension_label: str,
    ) -> List[Any]:
        """
        map_reduce 文档链的 map 阶段：对每个文本块并发调用 _invoke_json（with_structured_output）。
        单块失败记录日志后丢弃，不影响其他块；asyncio.gather 保证任一异常不阻断其他块。

        :param prompt: 业务 prompt（与 SYSTEM_PROMPT 拼接）
        :type prompt: str
        :param model: 期望的 Pydantic 模型
        :type model: type
        :param chunks_text: 文本块列表
        :type chunks_text: List[str]
        :param dimension_label: 维度标签，仅用于日志
        :type dimension_label: str
        :return: 成功的 payload_model 实例列表（顺序与输入一致）
        :rtype: List[Any]
        """
        semaphore = asyncio.Semaphore(LLM_CONCURRENCY)

        async def call_one(idx: int, chunk_text: str) -> Tuple[int, Optional[Any]]:
            started_at = monotonic()
            async with semaphore:
                try:
                    r = await self._invoke_json(SYSTEM_PROMPT, f"{prompt}\n\n{chunk_text}", model)
                    logger.info(
                        "LLM 分块完成 date={} slot={} dimension={} chunk={}/{} input_chars={} elapsed_seconds={:.3f}",
                        self._report_date,
                        self._time_slot,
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
                        self._report_date,
                        self._time_slot,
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
        return [r for _, r in pairs if r is not None]

    @staticmethod
    def _deterministic_ending_msgids(groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> Set[str]:
        """返回精确命中收尾话术的客户消息 ID。"""
        excluded: Set[str] = set()
        ending_texts = set(settings.CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS)
        for _, _, messages in groups:
            for message in messages:
                if int(message.get("sender_type") or 0) != 3:
                    continue
                content = unicodedata.normalize("NFKC", str(message.get("content") or "")).strip().rstrip("。！!~～")
                if content in ending_texts:
                    excluded.add(message["msgid"])
        return excluded

    def _resolve_source_from_evidence(
        self, items: List[Any], groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> None:
        """
        从条目已校验的 evidence_message_ids 反查来源群/客户（就地覆盖，不信任 LLM 预填值）。
        取第一条 sender_type=3（客户）的证据消息；无客户证据时来源字段置空。

        :param items: 带 evidence_message_ids 与来源字段的条目列表
        :type items: List[Any]
        :param groups: 多群消息列表 (roomid, room_name, messages)
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        """
        msg_index: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        for roomid, _room_name, msgs in groups:
            for m in msgs:
                msg_index[m["msgid"]] = (roomid, m)
        for item in items:
            source: Optional[Tuple[str, Dict[str, Any]]] = None
            for msgid in getattr(item, "evidence_message_ids", []) or []:
                entry = msg_index.get(msgid)
                if entry and int(entry[1].get("sender_type") or 0) == 3:
                    source = entry
                    break
            if source:
                item.roomid = source[0]
                item.customer_wx_user_id = str(source[1].get("from_user") or "") or None
            else:
                item.roomid = None
                item.customer_wx_user_id = None
            # 清空 LLM 预填名称，统一由 _backfill_source_names 补齐
            item.room_name = None
            item.customer_name = None

    async def _backfill_source_names(self, items: List[Any]) -> None:
        """
        用条目上的 roomid / customer_wx_user_id 批量补齐 room_name / customer_name（就地修改）。
        情绪/诉求/产品问题三维度共用。

        :param items: 带 roomid / customer_wx_user_id 字段的条目列表
        :type items: List[Any]
        """
        roomids = list({it.roomid for it in items if getattr(it, "roomid", None)})
        customer_ids = list({it.customer_wx_user_id for it in items if getattr(it, "customer_wx_user_id", None)})
        room_name_map = await RoomRepository(self.db).map_roomid_to_room_name(roomids) if roomids else {}
        customer_map = (
            await WecomExternalUserRepository(self.db).batch_get_by_wx_user_ids(customer_ids) if customer_ids else {}
        )
        for it in items:
            if it.roomid and not it.room_name:
                it.room_name = room_name_map.get(it.roomid)
            if it.customer_wx_user_id and not it.customer_name:
                it.customer_name = getattr(customer_map.get(it.customer_wx_user_id), "name", None)

    # ---------------- 0. 消息意图分类（收尾话术过滤）----------------

    def _pack_customer_messages_for_intent(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> Tuple[List[str], Set[str]]:
        """
        渲染仅含客户消息的文本，并按消息条数打包成多个 chunk。

        每个 chunk 最多容纳 ``INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`` 条客户消息。
        当某群消息跨越两个 chunk 时，新 chunk 开头会重新 emit 该群的群头，
        保证模型能看到每条消息所属群。

        设计理由：意图分类的 LLM 输出条目数与输入消息条数 1:1，按字符切分会导致
        单 chunk 仍含 100+ 条 → 输出 ~10KB → DeepSeek json_mode 在长输出下偶发漏引号。
        按消息条数切分（每块 ≤50 条）把单次输出控制在 ~5KB，显著提升稳定性。

        :param groups: 多群消息列表 (roomid, room_name, msgs)
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :return: (chunks 文本列表, 全部客户 msgid 集合)
        :rtype: Tuple[List[str], Set[str]]
        """
        chunks: List[str] = []
        valid: Set[str] = set()
        current_lines: List[str] = []
        current_count = 0
        pending_group_header: Optional[str] = None

        for roomid, room_name, msgs in groups:
            cust_msgs = [m for m in msgs if int(m.get("sender_type") or 0) == 3]
            if not cust_msgs:
                continue
            group_header = f"===== 群: {room_name or roomid} ====="
            for m in cust_msgs:
                if current_count == 0:
                    # chunk 开头：若处于某群中段，重新 emit 该群头；否则 emit 当前群头
                    current_lines.append(pending_group_header or group_header)
                valid.add(m["msgid"])
                content = (m.get("content") or "")[:120]
                current_lines.append(f"[{m['msgid']}] {content}")
                current_count += 1
                if current_count >= INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK:
                    current_lines.append("")
                    chunks.append("\n".join(current_lines))
                    current_lines = []
                    current_count = 0
                    pending_group_header = group_header  # 下一 chunk 若继续该群需补头
            # 群处理完毕后清掉 pending header（下一个群自带群头）
            pending_group_header = None

        if current_lines:
            chunks.append("\n".join(current_lines))
        return chunks, valid

    async def _classify_message_intents(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> Set[str]:
        """
        LLM 分类客户消息意图，返回应从配对中排除的 msgid 集合（acknowledgment + noise）。
        失败时返回空集（不过滤）。map_reduce 文档链：客户消息按条数打包 → 并发意图分类。

        :param groups: 多群消息列表
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :return: 应排除的 msgid 集合
        :rtype: Set[str]
        """
        non_empty = [g for g in groups if any(int(m.get("sender_type") or 0) == 3 for m in g[2])]
        if not non_empty:
            return set()
        chunks_text, valid = self._pack_customer_messages_for_intent(non_empty)
        if not chunks_text:
            return set()
        try:
            results = await self._map_invoke(
                INTENT_CLASSIFY_PROMPT,
                IntentClassificationResult,
                chunks_text,
                "IntentClassificationResult",
            )
        except Exception as exc:
            logger.opt(exception=True).warning(
                "意图分类失败，跳过过滤: error_type={} error={}",
                type(exc).__name__,
                str(exc),
            )
            return set()
        exclude: Set[str] = set()
        for result in results:
            for item in result.items:
                if item.msgid in valid and item.intent in ("acknowledgment", "noise"):
                    exclude.add(item.msgid)
        logger.info(
            "意图分类完成：排除 {} 条收尾/噪声消息（共 {} 条客户消息）",
            len(exclude),
            len(valid),
        )
        return exclude

    # ---------------- 1-6 六维分析 ----------------

    async def _analyze_demand(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> DemandAnalysisResult:
        """
        诉求内容分析（主题 + 5 类诉求 + 高频问题）— map_reduce 文档链。
        transcript → RecursiveCharacterTextSplitter 切块 → 并发结构化输出 → reduce 合并 evidence + 跨块主题去重。
        """
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return DemandAnalysisResult()
        full_transcript, all_valid = self._format_multi_group_transcript(non_empty)
        chunks_text = self._split_transcript(full_transcript)
        logger.info(
            "LLM 分块开始 date={} slot={} dimension=DemandAnalysisResult chunks={} input_chars={}",
            self._report_date,
            self._time_slot,
            len(chunks_text),
            len(full_transcript),
        )
        results = await self._map_invoke(DEMAND_PROMPT, DemandAnalysisResult, chunks_text, "DemandAnalysisResult")
        topics_all: List[DemandTopic] = []
        demands_all: List[Any] = []
        top_qs_all: List[Any] = []
        for r in results:
            topics_all.extend(self._filter_evidence(r.topics, all_valid))
            demands_all.extend(self._filter_evidence(r.demands, all_valid))
            top_qs_all.extend(self._filter_evidence(r.top_questions, all_valid))
        # 跨块主题合并
        if len(chunks_text) > 1:
            topics_all = await self._consolidate_topics([[t] for t in topics_all], all_valid)
        # 诉求分类条目从证据反查群/客户并补名称
        self._resolve_source_from_evidence(demands_all, non_empty)
        await self._backfill_source_names(demands_all)
        return DemandAnalysisResult(topics=topics_all, demands=demands_all, top_questions=top_qs_all)

    async def _consolidate_topics(
        self, partial_topics: List[List[DemandTopic]], all_valid_ids: set
    ) -> List[DemandTopic]:
        """跨块主题合并。"""
        flat = [t for topics in partial_topics for t in topics]
        if not flat:
            return []
        if len(partial_topics) <= 1:
            return self._filter_evidence(flat, all_valid_ids)
        payload = json.dumps(
            [[t.model_dump() for t in topics] for topics in partial_topics],
            ensure_ascii=False,
        )
        try:
            r = await self._invoke_json(
                SYSTEM_PROMPT,
                f"{CONSOLIDATION_PROMPT}\n\n{payload}",
                DemandAnalysisResult,
            )
            return self._filter_evidence(r.topics, all_valid_ids)
        except Exception as exc:
            logger.opt(exception=True).warning(
                "主题合并失败，退化为去重拼接: error_type={} error={}",
                type(exc).__name__,
                str(exc),
            )
            merged: Dict[str, DemandTopic] = {}
            for t in flat:
                if t.topic in merged:
                    merged[t.topic].count += t.count
                    merged[t.topic].evidence_message_ids = list(
                        dict.fromkeys(merged[t.topic].evidence_message_ids + t.evidence_message_ids)
                    )
                else:
                    merged[t.topic] = t.model_copy(deep=True)
            return self._filter_evidence(list(merged.values()), all_valid_ids)

    async def _analyze_sentiment(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> SentimentAnalysisResult:
        """客户情绪分析（LLM 输出 roomid/customer_wx_user_id，共用方法补客户名/群名）。"""
        result = await self._run_dimension(groups, SENTIMENT_PROMPT, SentimentAnalysisResult, "items")
        await self._backfill_source_names(result.items)
        return result

    async def _analyze_service_quality(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> ServiceQualityResult:
        """服务效果分析。"""
        return await self._run_dimension(groups, SERVICE_QUALITY_PROMPT, ServiceQualityResult, "issues")

    async def _analyze_product_issues(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> ProductIssuesResult:
        """产品/活动问题分析。"""
        result = await self._run_dimension(groups, PRODUCT_ISSUES_PROMPT, ProductIssuesResult, "items")
        non_empty = [g for g in groups if g[2]]
        self._resolve_source_from_evidence(result.items, non_empty)
        await self._backfill_source_names(result.items)
        return result

    async def _analyze_risk(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> RiskAnalysisResult:
        """社群风险分析。"""
        return await self._run_dimension(groups, RISK_PROMPT, RiskAnalysisResult, "items")

    async def _analyze_segmentation(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> CustomerSegmentationResult:
        """
        客户分层画像 — map_reduce 文档链（无证据校验，按客户聚合）。
        transcript → 切块 → 并发结构化输出 → 客户去重合并。
        """
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return CustomerSegmentationResult()
        full_transcript, _ = self._format_multi_group_transcript(non_empty)
        chunks_text = self._split_transcript(full_transcript)
        logger.info(
            "LLM 分块开始 date={} slot={} dimension=CustomerSegmentationResult chunks={} input_chars={}",
            self._report_date,
            self._time_slot,
            len(chunks_text),
            len(full_transcript),
        )
        results = await self._map_invoke(
            SEGMENTATION_PROMPT,
            CustomerSegmentationResult,
            chunks_text,
            "CustomerSegmentationResult",
        )
        collected: List[CustomerSegment] = []
        for r in results:
            collected.extend(r.items)
        # 同一 customer_wx_user_id 取首次出现的标签
        seen: Dict[str, CustomerSegment] = {}
        for seg in collected:
            if seg.customer_wx_user_id and seg.customer_wx_user_id not in seen:
                seen[seg.customer_wx_user_id] = seg
        return CustomerSegmentationResult(items=list(seen.values()))

    async def _run_dimension(
        self,
        groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        prompt: str,
        model: type,
        list_field: str,
    ) -> Any:
        """
        通用六维分析执行器（map_reduce 文档链）：transcript → RecursiveCharacterTextSplitter 切块 → 并发结构化输出 → reduce 合并 + 证据校验。
        """
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return model()
        full_transcript, all_valid = self._format_multi_group_transcript(non_empty)
        chunks_text = self._split_transcript(full_transcript)
        logger.info(
            "LLM 分块开始 date={} slot={} dimension={} chunks={} input_chars={}",
            self._report_date,
            self._time_slot,
            model.__name__,
            len(chunks_text),
            len(full_transcript),
        )
        results = await self._map_invoke(prompt, model, chunks_text, model.__name__)
        if not results:
            return model()
        base = results[0]
        merged_items: List[Any] = []
        for r in results:
            merged_items.extend(getattr(r, list_field) or [])
        merged_items = self._filter_evidence(merged_items, all_valid)
        setattr(base, list_field, merged_items)
        return base

    # ---------------- 行为数据（算法算，非 LLM）----------------

    def _compute_behavior_analysis(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> Dict[str, Any]:
        """从消息流算行为数据：发言时段分布、客户活跃分层、@客服频率。"""
        slot_counter: Counter = Counter()
        customer_msg_count: Counter = Counter()
        at_service_count = 0
        total_customer_msgs = 0
        for _roomid, _room_name, msgs in groups:
            for m in msgs:
                sender_type = int(m.get("sender_type") or 0)
                msgtime = int(m.get("msgtime") or 0)
                hour = datetime.fromtimestamp(msgtime / 1000, tz=CST).hour if msgtime else 0
                if sender_type == 3:
                    total_customer_msgs += 1
                    uid = str(m.get("from_user") or "")
                    if uid:
                        customer_msg_count[uid] += 1
                    slot_counter[_time_slot(hour)] += 1
                    content = str(m.get("content") or "")
                    if "@" in content and ("客服" in content or "小助手" in content):
                        at_service_count += 1
        # 客户活跃分层
        counts = sorted(customer_msg_count.values(), reverse=True)
        active = sum(1 for c in counts if c >= 10)
        regular = sum(1 for c in counts if 3 <= c < 10)
        lurker = sum(1 for c in counts if c < 3)
        total_slots = sum(slot_counter.values()) or 1
        return {
            "customer_message_count": total_customer_msgs,
            "slot_distribution": {
                k: {"count": v, "percent": round(v / total_slots * 100, 1)} for k, v in slot_counter.items()
            },
            "customer_active_layers": {
                "active": active,
                "regular": regular,
                "lurker": lurker,
            },
            "at_service_count": at_service_count,
        }

    # ---------------- 配对 → 事件 ----------------

    async def _build_events(
        self,
        report_date: date,
        time_slot: str,
        groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        exclude_msgids: Set[str],
        slot_start_ms: Optional[int] = None,
        slot_end_ms: Optional[int] = None,
        bindings_map: Optional[Dict[str, ResponderResolution]] = None,
    ) -> Tuple[List[ChatAnalysisReplyEvent], Dict[str, Any]]:
        """
        对每个群跑配对算法（排除收尾话术、按 slot 窗口过滤、绑定组口径只认有效回复人集合），拼装 ORM 事件。

        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :param bindings_map: roomid → 解析结果(有效回复人集合 + 负责模式)
        :return: (事件列表, 意图分类摘要)
        """
        all_userids: List[str] = []
        for _, _, msgs in groups:
            for m in msgs:
                uid = str(m.get("from_user") or "")
                if uid:
                    all_userids.append(uid)
        staff_map = await StaffRepository(self.db).map_active_by_wx_user_ids(all_userids)
        customer_map = await WecomExternalUserRepository(self.db).batch_get_by_wx_user_ids(all_userids)

        timeout_spec = TimeoutSpecification(settings.CHAT_ANALYSIS_TIMEOUT_SECONDS)
        events: List[ChatAnalysisReplyEvent] = []
        for roomid, room_name, msgs in groups:
            # 过滤掉被意图分类标记为 acknowledgment/noise 的客户消息
            filtered = [m for m in msgs if m["msgid"] not in exclude_msgids]
            # 绑定组口径：只认有效回复人集合内的回复；resolution 携带负责模式用于打标
            resolution = bindings_map.get(roomid) if bindings_map else None
            bound_set = resolution.responder_wx_user_ids if resolution else None
            responsibility_mode = resolution.mode if resolution else None
            # 独占群且绑定恰 1 人：记录指派负责人，供未回复归个人
            assigned_staff_id: Optional[int] = None
            if resolution is not None and responsibility_mode == "exclusive":
                sids = list(resolution.responder_staff_ids)
                if len(sids) == 1:
                    assigned_staff_id = sids[0]
            pair_events: List[PairingEvent] = self.pairing.pair(
                filtered,
                slot_start_ms=slot_start_ms,
                slot_end_ms=slot_end_ms,
                bound_responder_user_ids=bound_set,
            )
            msgid2sender = {m["msgid"]: m for m in msgs}
            for pe in pair_events:
                responder_staff = None
                responder_wx_user_id = None
                if pe.responder_type == 2 and pe.reply_msgid:
                    responder_wx_user_id = (msgid2sender.get(pe.reply_msgid) or {}).get("from_user")
                    responder_staff = staff_map.get(responder_wx_user_id) if responder_wx_user_id else None
                customer = customer_map.get(pe.customer_wx_user_id)
                department_id = getattr(responder_staff, "department_id", None) if responder_staff else None
                events.append(
                    ChatAnalysisReplyEvent(
                        report_date=report_date,
                        time_slot=time_slot,
                        roomid=roomid,
                        room_name=room_name,
                        customer_wx_user_id=pe.customer_wx_user_id,
                        customer_name=getattr(customer, "name", None),
                        question_msgid=pe.question_msgid,
                        question_msgtime=pe.question_msgtime,
                        question_content=pe.question_content,
                        reply_msgid=pe.reply_msgid,
                        reply_msgtime=pe.reply_msgtime,
                        reply_duration_seconds=pe.reply_duration_seconds,
                        responder_type=pe.responder_type,
                        staff_id=getattr(responder_staff, "id", None),
                        staff_name=getattr(responder_staff, "name", None),
                        responder_wx_user_id=responder_wx_user_id,
                        department_id=department_id,
                        bucket=pe.bucket,
                        responsibility_mode=responsibility_mode,
                        assignment_time_slot=(time_slot if resolution is not None else None),
                        is_timeout=timeout_spec.is_satisfied(pe.reply_duration_seconds),
                        assigned_staff_id=assigned_staff_id,
                    )
                )
        intent_summary = {
            "excluded_msgids": list(exclude_msgids),
            "excluded_count": len(exclude_msgids),
        }
        return events, intent_summary

    # ---------------- 主流程 ----------------

    def _slot_window_ms(self, report_date: date, time_slot: str) -> Tuple[int, int]:
        """
        按 TIME_SLOTS 配置计算时段窗口的毫秒时间戳（上海时区）。
        :return: (slot_start_ms, slot_end_ms)
        :rtype: Tuple[int, int]
        """
        sh, sm, eh, em = TIME_SLOTS[time_slot]
        start = datetime(report_date.year, report_date.month, report_date.day, sh, sm, tzinfo=CST)
        if eh == 24:
            # Python datetime 不允许 hour=24，等价于次日 00:00
            end = datetime(report_date.year, report_date.month, report_date.day, tzinfo=CST) + timedelta(days=1)
        else:
            end = datetime(report_date.year, report_date.month, report_date.day, eh, em, tzinfo=CST)
        return int(start.timestamp() * 1000), int(end.timestamp() * 1000)

    async def process_slot(
        self,
        report_date: date,
        time_slot: str,
        skip_llm: bool = False,
        max_llm_rooms: Optional[int] = None,
        markdown: bool = True,
    ) -> str:
        """
        处理某日某时段的跨群聊天分析报告。
        :param report_date: 报告日期
        :param time_slot: day / evening / night
        :param skip_llm: True 时跳过 LLM 分析
        :param max_llm_rooms: 仅对消息最多的前 N 个群跑 LLM 分析
        :param markdown: True 时生成 Markdown 全文
        :return: succeeded / skipped / failed
        :rtype: str
        """
        started_at = monotonic()
        self._report_date = report_date
        self._time_slot = time_slot
        logger.info("聊天分析报告时段开始 date={} slot={}", report_date, time_slot)
        slot_start_ms, slot_end_ms = self._slot_window_ms(report_date, time_slot)
        scan_start = datetime.fromtimestamp(slot_start_ms / 1000, tz=CST)
        scan_end = datetime.fromtimestamp(slot_end_ms / 1000, tz=CST)

        records = await self._load_group_records(report_date)
        burst_threshold = settings.CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD
        groups_raw: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        dropped_burst_msgs = 0
        dropped_notice_msgs = 0
        for rec in records:
            normalized = self.normalize_messages(rec.messages_json or [])
            filtered_notices = self._drop_notice_messages(normalized)
            dropped_notice_msgs += len(normalized) - len(filtered_notices)
            deduped = self._dedup_bursts(filtered_notices, burst_threshold)
            dropped_burst_msgs += len(filtered_notices) - len(deduped)
            groups_raw.append((rec.roomid, rec.room_name or "", deduped))
        if dropped_notice_msgs:
            logger.info(
                "聊天分析报告通知标识消息过滤: date={} slot={} dropped={} type=maiqing_consult_notice",
                report_date,
                time_slot,
                dropped_notice_msgs,
            )
        if dropped_burst_msgs:
            logger.info(
                "聊天分析报告连续重复消息去重: date={} slot={} dropped={} threshold={}",
                report_date,
                time_slot,
                dropped_burst_msgs,
                burst_threshold,
            )
        fingerprint = self.source_fingerprint([(roomid, msgs) for roomid, _, msgs in groups_raw])

        existing = await self.repository.get_by_date_and_slot(report_date, time_slot)
        if existing and existing.status == "succeeded" and existing.source_fingerprint == fingerprint:
            logger.info(
                "聊天分析报告时段完成 date={} slot={} result=skipped rooms={} events=0 elapsed_seconds={:.3f}",
                report_date,
                time_slot,
                len(groups_raw),
                monotonic() - started_at,
            )
            return "skipped"
        if existing and existing.source_fingerprint == fingerprint and existing.retry_count >= MAX_RETRY_COUNT:
            logger.info(
                "聊天分析报告时段完成 date={} slot={} result=skipped rooms={} events=0 elapsed_seconds={:.3f}",
                report_date,
                time_slot,
                len(groups_raw),
                monotonic() - started_at,
            )
            return "skipped"

        if existing is None:
            report = ChatAnalysisReport(
                report_date=report_date,
                time_slot=time_slot,
                status="generating",
                source_fingerprint=fingerprint,
                scan_window_start=scan_start,
                scan_window_end=scan_end,
                prompt_version=PROMPT_VERSION,
            )
            self.db.add(report)
        else:
            if existing.source_fingerprint != fingerprint:
                existing.retry_count = 0
            existing.source_fingerprint = fingerprint
            existing.scan_window_start = scan_start
            existing.scan_window_end = scan_end
            existing.status = "generating"
            existing.last_error = None
            report = existing
        await self.db.commit()

        last_error: Optional[str] = None
        try:
            # 0. 意图分类（过滤收尾话术）——skip_llm 时跳过
            exclude_msgids: Set[str] = self._deterministic_ending_msgids(groups_raw)
            intent_summary: Dict[str, Any] = {
                "excluded_msgids": list(exclude_msgids),
                "excluded_count": len(exclude_msgids),
            }
            if not skip_llm:
                try:
                    exclude_msgids |= await self._classify_message_intents(groups_raw)
                    intent_summary = {
                        "excluded_msgids": list(exclude_msgids),
                        "excluded_count": len(exclude_msgids),
                    }
                except Exception as exc:
                    last_error = type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "意图分类异常: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )

            # 0.1 加载配对口径（绑定群只考核负责人；特殊分组值班群按并集口径）
            bindings_map = await map_roomid_to_bound_responders(
                self.db, [(r.roomid, r.room_name or "") for r in records], time_slot
            )

            # 1. 配对 → 事件落库（排除收尾话术 + slot 窗口 + 绑定过滤）
            events, intent_summary = await self._build_events(
                report_date,
                time_slot,
                groups_raw,
                exclude_msgids,
                slot_start_ms=slot_start_ms,
                slot_end_ms=slot_end_ms,
                bindings_map=bindings_map,
            )
            await self.repository.replace_events(report_date, time_slot, events)

            # 2. 行为数据（算法算，始终全量）
            behavior = self._compute_behavior_analysis(groups_raw)

            # 3. 六维 LLM 分析（每维独立 1 次跨群打包调用；skip_llm 时跳过）
            demand_result = DemandAnalysisResult()
            sentiment_result = SentimentAnalysisResult()
            service_result = ServiceQualityResult()
            product_result = ProductIssuesResult()
            risk_result = RiskAnalysisResult()
            segmentation_result = CustomerSegmentationResult()
            if skip_llm:
                logger.info("已跳过 LLM 分析（skip_llm=True）slot={}", time_slot)
            else:
                groups_for_llm = groups_raw
                if max_llm_rooms is not None:
                    groups_for_llm = sorted(groups_raw, key=lambda g: len(g[2]), reverse=True)[:max_llm_rooms]
                    logger.info(
                        "LLM 分析限定为消息最多的 {} 个群（共 {} 群）",
                        len(groups_for_llm),
                        len(groups_raw),
                    )
                try:
                    demand_result = await self._analyze_demand(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "诉求内容分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
                try:
                    sentiment_result = await self._analyze_sentiment(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "情绪分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
                try:
                    service_result = await self._analyze_service_quality(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "服务效果分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
                try:
                    product_result = await self._analyze_product_issues(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "产品问题分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
                try:
                    risk_result = await self._analyze_risk(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "社群风险分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
                try:
                    segmentation_result = await self._analyze_segmentation(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "客户分层分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )

            # 4. KPI / 员工时效 / 客户咨询量（员工时效改为事件投影 + 归责策略双轨聚合）
            overview = await self.repository.aggregate_overview(report_date, time_slot)
            customer_volume = await self.repository.aggregate_customer_volume(report_date, time_slot, DEFAULT_TOP_N)
            message_count_by_wx = self._compute_staff_message_counts(groups_raw, slot_start_ms, slot_end_ms)
            slot_events = await self.repository.list_slot_events(report_date, time_slot)
            attribution_events = [
                AttributionEvent(
                    staff_id=e.staff_id,
                    staff_name=e.staff_name,
                    department_id=e.department_id,
                    responder_wx_user_id=e.responder_wx_user_id,
                    roomid=e.roomid,
                    responsibility_mode=e.responsibility_mode,
                    reply_duration_seconds=e.reply_duration_seconds,
                    is_timeout=e.is_timeout,
                    responder_type=e.responder_type,
                    assigned_staff_id=e.assigned_staff_id,
                )
                for e in slot_events
            ]
            staff_snapshot = await self._aggregate_staff_timeliness(attribution_events, message_count_by_wx)

            # 5. 写回各 JSON 字段
            report.overview_json = overview
            report.staff_snapshot_json = staff_snapshot
            report.customer_volume_json = {"items": customer_volume}
            report.behavior_analysis_json = behavior
            report.intent_classification_json = intent_summary
            report.demand_analysis_json = {
                "topics": [t.model_dump() for t in demand_result.topics],
                "demands": [d.model_dump() for d in demand_result.demands],
                "top_questions": [q.model_dump() for q in demand_result.top_questions],
            }
            report.sentiment_analysis_json = {
                "summary": sentiment_result.summary.model_dump(),
                "items": [s.model_dump() for s in sentiment_result.items],
            }
            report.product_issues_json = {"items": [p.model_dump() for p in product_result.items]}
            report.service_quality_json = {
                "resolution_rate": service_result.resolution_rate,
                "closed_loop_count": service_result.closed_loop_count,
                "unresolved_count": service_result.unresolved_count,
                "issues": [i.model_dump() for i in service_result.issues],
                "script_shortcomings": service_result.script_shortcomings,
            }
            report.risk_analysis_json = {
                "group_atmosphere": risk_result.group_atmosphere,
                "items": [r.model_dump() for r in risk_result.items],
            }
            report.customer_segmentation_json = {
                "items": [s.model_dump() for s in segmentation_result.items],
            }
            report.model_name = getattr(get_llm(), "model_name", None)
            report.status = "succeeded"
            report.generated_at = datetime.now(timezone.utc)
            report.last_error = last_error
            # Markdown 全文
            if markdown:
                try:
                    timeout_events, timeout_total = await self.repository.list_timeout_conversations(
                        report_date, time_slot, None, 1, 50
                    )
                    report.report_markdown = self._build_markdown(
                        report=report,
                        demand_result=demand_result,
                        sentiment_result=sentiment_result,
                        service_result=service_result,
                        product_result=product_result,
                        risk_result=risk_result,
                        segmentation_result=segmentation_result,
                        timeout_events=timeout_events,
                        timeout_total=timeout_total,
                    )
                except Exception as exc:
                    logger.opt(exception=True).warning(
                        "Markdown 生成失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )
            await self.db.commit()
            logger.info(
                "聊天分析报告时段完成 date={} slot={} result=succeeded rooms={} events={} excluded={} elapsed_seconds={:.3f}",
                report_date,
                time_slot,
                len(groups_raw),
                len(events),
                len(exclude_msgids),
                monotonic() - started_at,
            )
            return "succeeded"
        except Exception as exc:
            await self.db.rollback()
            report = await self.repository.get_by_date_and_slot(report_date, time_slot)
            if report is not None:
                report.status = "failed"
                report.retry_count += 1
                report.last_error = type(exc).__name__[:200]
                await self.db.commit()
            logger.opt(exception=True).warning(
                "聊天分析报告时段完成 date={} slot={} result=failed rooms={} elapsed_seconds={:.3f} error_type={} error={}",
                report_date,
                time_slot,
                len(groups_raw),
                monotonic() - started_at,
                type(exc).__name__,
                str(exc),
            )
            return "failed"

    async def process_date(
        self,
        report_date: date,
        skip_llm: bool = False,
        max_llm_rooms: Optional[int] = None,
        markdown: bool = True,
        time_slots: Optional[List[str]] = None,
        clear_existing: bool = False,
    ) -> Dict[str, str]:
        """
        处理某日的全部时段报告（编排层：循环 day + evening 两槽）。
        :param time_slots: 指定时段子集，默认 ["day", "evening"]
        :param clear_existing: True 时先硬删除该日全部时段的报告+事件，强制重生成（跳过幂等）
        :return: {time_slot: outcome}
        :rtype: Dict[str, str]
        """
        if clear_existing:
            cleared = await self.repository.clear_by_date(report_date)
            await self.db.commit()
            logger.info("已清空 {} 旧报告 {} 份（含事件），即将重生成", report_date, cleared)
        slots = time_slots or list(TIME_SLOTS.keys())
        results: Dict[str, str] = {}
        for slot in slots:
            results[slot] = await self.process_slot(
                report_date,
                slot,
                skip_llm=skip_llm,
                max_llm_rooms=max_llm_rooms,
                markdown=markdown,
            )
        # 企微机器人推送（暂未启用：需先在企微后台配置「企业可信 IP」+ 校验 Secret）
        # 待 IP 白名单与 Secret 就绪后，取消下方注释即可自动推送成功的报告
        # for report in await self.repository.list_succeeded_by_date(report_date):
        #     await send_report_markdown(report)
        return results

    async def _map_department_names(self, department_ids: List[int]) -> Dict[int, str]:
        """批量查询部门 id → 名称映射（走 DepartmentRepository）。"""
        return await DepartmentRepository(self.db).map_names_by_ids(department_ids)

    @staticmethod
    def _compute_staff_message_counts(
        groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        slot_start_ms: int,
        slot_end_ms: int,
    ) -> Dict[str, int]:
        """
        统计当前时段窗口内每个 wx_user_id 发出的 sender_type=2 消息数（员工活跃度，独立于配对事件）。

        :param groups: 多群消息列表
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :return: wx_user_id → 时段内消息数
        :rtype: Dict[str, int]
        """
        counts: Counter = Counter()
        for _roomid, _room_name, msgs in groups:
            for m in msgs:
                if int(m.get("sender_type") or 0) != 2:
                    continue
                msgtime = int(m.get("msgtime") or 0)
                if msgtime < slot_start_ms or msgtime >= slot_end_ms:
                    continue
                uid = str(m.get("from_user") or "")
                if uid:
                    counts[uid] += 1
        return dict(counts)

    async def _aggregate_staff_timeliness(
        self,
        events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
    ) -> Dict[str, Any]:
        """
        按负责模式双轨聚合员工时效（独占 / 共享 + 未匹配回复人）。

        :param events: 时段全部事件（归责投影）
        :type events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :return: {exclusive, shared, unmatched_responders}
        :rtype: Dict[str, Any]
        """
        exclusive_events = [e for e in events if e.responsibility_mode == MODE_EXCLUSIVE]
        shared_events = [e for e in events if e.responsibility_mode == MODE_SHARED]
        none_events = [e for e in events if e.responsibility_mode is None]
        dept_ids = {e.department_id for e in events if e.department_id is not None}
        dept_name_map = await self._map_department_names(list(dept_ids))
        exclusive_track = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE).aggregate(
            exclusive_events, message_count_by_wx, dept_name_map
        )
        shared_track = AttributionStrategyFactory.resolve(MODE_SHARED).aggregate(
            shared_events, message_count_by_wx, dept_name_map
        )
        unmatched_responders = self._aggregate_unmatched(none_events, message_count_by_wx)
        return {
            "exclusive": exclusive_track,
            "shared": shared_track,
            "unmatched_responders": unmatched_responders,
        }

    @staticmethod
    def _aggregate_unmatched(
        none_events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
    ) -> List[Dict[str, Any]]:
        """未绑定群（mode=None）的人工回复按回复人聚合（去重群数 + 回合数 + 发送消息量）。

        注意：此处仅收 staff_id 为 None 的未匹配回复人；未绑定群中已匹配员工的回复不进入任何轨道
        （设计意图：仅绑定组覆盖的群参与员工时效考核），如需考核请先完成绑定。
        """
        by_wx: Dict[str, Dict[str, Any]] = {}
        for e in none_events:
            if e.staff_id is not None or e.responder_type != 2:
                continue
            if e.reply_duration_seconds is None or not e.responder_wx_user_id:
                continue
            entry = by_wx.setdefault(
                e.responder_wx_user_id,
                {"responder_wx_user_id": e.responder_wx_user_id, "replied_rooms": set(), "reply_count": 0},
            )
            entry["replied_rooms"].add(e.roomid)
            entry["reply_count"] += 1
        return [
            {
                "responder_wx_user_id": wx,
                "replied_room_count": len(v["replied_rooms"]),
                "reply_count": v["reply_count"],
                "message_count": message_count_by_wx.get(wx, 0),
            }
            for wx, v in by_wx.items()
        ]

    @staticmethod
    def _group_staff_by_department(
        staff_timeliness: List[Dict[str, Any]], dept_name_map: Dict[int, str]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """按部门分组已归属员工，并单列未分配部门员工。"""
        grouped: Dict[int, Dict[str, Any]] = {}
        unassigned_department_staffs: List[Dict[str, Any]] = []
        for staff in staff_timeliness:
            department_id = staff["department_id"]
            item = {
                "staff_id": staff["staff_id"],
                "staff_name": staff["staff_name"],
                "buckets": staff["buckets"],
                "reply_count": staff.get("reply_count", 0),
                "message_count": staff.get("message_count", 0),
            }
            if department_id is None:
                unassigned_department_staffs.append(item)
                continue
            entry = grouped.setdefault(
                department_id,
                {
                    "department_id": department_id,
                    "department_name": dept_name_map.get(department_id, ""),
                    "staffs": [],
                },
            )
            entry["staffs"].append(item)
        return (
            sorted(grouped.values(), key=lambda department: department["department_id"]),
            unassigned_department_staffs,
        )

    # ---------------- Markdown 生成 ----------------

    _BUCKET_LABELS: Dict[str, str] = {
        "under_1": "<1分钟",
        "1_5": "1-5分钟",
        "5_15": "5-15分钟",
        "15_30": "15-30分钟",
        "over_30": ">30分钟",
        "unanswered": "未回复",
    }
    _BUCKET_ORDER_MD: Tuple[str, ...] = (
        "under_1",
        "1_5",
        "5_15",
        "15_30",
        "over_30",
        "unanswered",
    )
    _TAG_LABELS: Dict[str, str] = {
        "novice": "小白用户",
        "veteran": "资深老客",
        "picky": "挑剔型",
        "fan": "忠实粉丝",
        "bargain_hunter": "薅羊毛",
        "regular": "普通客户",
    }
    _SLOT_LABELS: Dict[str, str] = {
        "morning": "上午(6-12)",
        "afternoon": "下午(12-18)",
        "evening": "晚间(18-24)",
        "night": "夜间(0-6)",
    }

    def _build_markdown(
        self,
        report: ChatAnalysisReport,
        demand_result: DemandAnalysisResult,
        sentiment_result: SentimentAnalysisResult,
        service_result: ServiceQualityResult,
        product_result: ProductIssuesResult,
        risk_result: RiskAnalysisResult,
        segmentation_result: CustomerSegmentationResult,
        timeout_events: List[Any],
        timeout_total: int,
    ) -> str:
        """把全部维度结果拼装成管理层日报 Markdown 全文。"""
        rd = report.report_date.isoformat()
        slot_label = SLOT_LABELS.get(report.time_slot, report.time_slot)
        lines: List[str] = [f"# {rd} 聊天分析报告（{slot_label}）", ""]
        gen_at = report.generated_at.strftime("%Y-%m-%d %H:%M:%S") if report.generated_at else "-"
        lines += [
            f"> 时段: {slot_label}",
            f"> 生成时间: {gen_at}",
            f"> 数据范围: {report.scan_window_start.strftime('%Y-%m-%d %H:%M')} ~ "
            f"{report.scan_window_end.strftime('%Y-%m-%d %H:%M')}",
            f"> 模型: {report.model_name or '-'} | 提示词版本: {report.prompt_version}",
            "",
        ]

        # 一、一览图 KPI
        ov = report.overview_json or {}
        buckets = ov.get("buckets", {}) or {}
        lines.append("## 一、一览图 KPI")
        lines += [
            f"- 总回合数: **{ov.get('total_turns', 0)}**（已过滤收尾话术）",
            f"- 平均回复时长: **{ov.get('avg_reply_seconds', 0)} 秒**",
            f"- 未回复数: **{ov.get('unanswered_count', 0)}**",
            f"- 参与客户数: **{ov.get('customer_count', 0)}**",
            f"- 活跃员工数: **{ov.get('staff_count', 0)}**",
            "",
            "### 回复时长分桶分布",
            "| 分桶 | 次数 | 占比 |",
            "|---|---:|---:|",
        ]
        total_b = sum(int(buckets.get(k, 0)) for k in self._BUCKET_ORDER_MD) or 1
        for k in self._BUCKET_ORDER_MD:
            cnt = int(buckets.get(k, 0))
            lines.append(f"| {self._BUCKET_LABELS[k]} | {cnt} | {round(cnt / total_b * 100, 1)}% |")
        lines.append("")

        # 二、行为数据
        beh = report.behavior_analysis_json or {}
        lines.append("## 二、行为数据")
        lines.append(f"- 客户消息总数: **{beh.get('customer_message_count', 0)}**")
        slot_dist = beh.get("slot_distribution", {}) or {}
        if slot_dist:
            lines.append("- 发言时段分布:")
            for k in ("morning", "afternoon", "evening", "night"):
                if k in slot_dist:
                    v = slot_dist[k]
                    lines.append(f"  - {self._SLOT_LABELS.get(k, k)}: {v.get('count', 0)} ({v.get('percent', 0)}%)")
        layers = beh.get("customer_active_layers", {}) or {}
        lines.append(
            f"- 客户活跃分层: 活跃(≥10条) **{layers.get('active', 0)}** / 普通(3-9条) **{layers.get('regular', 0)}** / 潜水(<3条) **{layers.get('lurker', 0)}**"
        )
        lines.append(f"- @客服次数: **{beh.get('at_service_count', 0)}**")
        lines.append("")

        # 三、诉求内容
        lines.append("## 三、诉求内容分析")
        topics = demand_result.topics
        if topics:
            lines.append("### 主题分布")
            for idx, t in enumerate(topics, 1):
                sample = f" — 代表问题: {t.sample_question}" if t.sample_question else ""
                lines.append(f"{idx}. **{t.topic}** ({t.count} 次){sample}")
            lines.append("")
        demands = demand_result.demands
        if demands:
            cat_labels = {
                "consultation": "咨询",
                "feedback": "反馈",
                "complaint": "投诉",
                "suggestion": "建议",
                "order": "成交",
                "irrelevant": "无关",
            }
            lines.append("### 诉求分类")
            lines += ["| 类别 | 诉求 | 说明 | 客户 | 群 |", "|---|---|---|---|---|"]
            for d in demands:
                customer = d.customer_name or d.customer_wx_user_id or "-"
                room = d.room_name or d.roomid or "-"
                lines.append(
                    f"| {cat_labels.get(d.category, d.category)} | {d.title} | {d.detail} | {customer} | {room} |"
                )
            lines.append("")

        # 四、客户情绪
        lines.append("## 四、客户情绪分析")
        summ = sentiment_result.summary
        lines.append(
            f"- 正向 **{summ.positive_count}** / 中性 **{summ.neutral_count}** / 负向 **{summ.negative_count}**（高烈度 **{summ.high_intensity_negative}**）"
        )
        if sentiment_result.items:
            lines += [
                "",
                "| 极性 | 烈度 | 客户 | 群 | 内容摘要 |",
                "|---|---|---|---|---|",
            ]
            for it in sentiment_result.items[:30]:
                customer = it.customer_name or it.customer_wx_user_id or "-"
                room = it.room_name or it.roomid or "-"
                content = (it.content or "")[:50].replace("|", "/").replace("\n", " ")
                lines.append(f"| {it.polarity} | {it.intensity} | {customer} | {room} | {content} |")
        lines.append("")

        # 五、服务效果
        lines.append("## 五、服务效果分析")
        rr = service_result.resolution_rate
        rr_str = f"{round(rr * 100, 1)}%" if rr is not None else "-"
        lines.append(
            f"- 一次性解决率: **{rr_str}** | 闭环 {service_result.closed_loop_count} / 未闭环 {service_result.unresolved_count}"
        )
        if service_result.script_shortcomings:
            lines.append("- 话术短板:")
            for sc in service_result.script_shortcomings:
                lines.append(f"  - {sc}")
        if service_result.issues:
            lines += ["", "### 服务质量问题", "| 类别 | 描述 | 员工 |", "|---|---|---|"]
            cat_labels = {
                "unresolved": "未解决",
                "repeat_question": "重复追问",
                "vague_answer": "回答含糊",
                "shirk": "推诿",
                "knowledge_gap": "知识盲区",
                "slow_handling": "处理慢",
            }
            for it in service_result.issues[:20]:
                lines.append(
                    f"| {cat_labels.get(it.category, it.category)} | {it.description} | {it.staff_name or '-'} |"
                )
        lines.append("")

        # 六、产品/活动问题
        lines.append("## 六、产品 / 活动问题")
        if product_result.items:
            kind_labels = {
                "product_pain": "产品痛点",
                "activity_bug": "活动bug",
                "copy_ambiguity": "文案歧义",
                "feature_gap": "功能缺失",
            }
            lines += [
                "| 类别 | 问题 | 建议 | 严重度 | 客户 | 群 |",
                "|---|---|---|---|---|---|",
            ]
            for p in product_result.items:
                customer = p.customer_name or p.customer_wx_user_id or "-"
                room = p.room_name or p.roomid or "-"
                lines.append(
                    f"| {kind_labels.get(p.kind, p.kind)} | {p.title} | {p.detail} | {p.severity} | {customer} | {room} |"
                )
        else:
            lines.append("_暂无_")
        lines.append("")

        # 七、社群风险
        lines.append("## 七、社群风险")
        if risk_result.group_atmosphere:
            lines.append(f"- 群氛围: {risk_result.group_atmosphere}")
        if risk_result.items:
            kind_labels = {
                "advertisement": "广告引流",
                "public_opinion": "舆情",
                "group_complaint": "群体投诉",
                "violation": "违规",
                "competitor": "竞品",
            }
            lines += ["", "| 类别 | 描述 | 严重度 |", "|---|---|---|"]
            for r in risk_result.items:
                lines.append(f"| {kind_labels.get(r.kind, r.kind)} | {r.description} | {r.severity} |")
        else:
            lines.append("- 未识别到明显风险")
        lines.append("")

        # 八、客户分层画像
        lines.append("## 八、客户分层画像")
        if segmentation_result.items:
            lines += ["| 客户 | 标签 | 依据 | 发言数 |", "|---|---|---|---:|"]
            for seg in segmentation_result.items:
                tag = self._TAG_LABELS.get(seg.tag, seg.tag)
                name = seg.customer_name or seg.customer_wx_user_id
                lines.append(f"| {name} | {tag} | {seg.reason} | {seg.message_count} |")
        else:
            lines.append("_暂无_")
        lines.append("")

        # 九、超时会话清单
        lines.append(f"## 九、超 15 分钟未回复会话清单（共 {timeout_total} 条，下表为等待时长 TOP）")
        if not timeout_events:
            lines.append("_暂无超时会话_")
        else:
            lines += [
                "| 群名 | 客户 | 问题摘要 | 提问时间 | 回复人 | 等待时长 | 分桶 |",
                "|---|---|---|---|---|---|---|",
            ]
            for e in timeout_events:
                qtime = (
                    datetime.fromtimestamp((e.question_msgtime or 0) / 1000, tz=CST).strftime("%H:%M:%S")
                    if e.question_msgtime
                    else "-"
                )
                responder = "机器人" if e.responder_type == 1 else (e.staff_name or "-")
                if e.reply_duration_seconds is None:
                    duration = "未回复"
                elif e.reply_duration_seconds < 3600:
                    duration = f"{e.reply_duration_seconds // 60}分{e.reply_duration_seconds % 60}秒"
                else:
                    duration = f"{e.reply_duration_seconds // 3600}时{(e.reply_duration_seconds % 3600) // 60}分"
                question = (e.question_content or "")[:40].replace("|", "/").replace("\n", " ")
                lines.append(
                    f"| {e.room_name or e.roomid} | {e.customer_name or e.customer_wx_user_id} | "
                    f"{question} | {qtime} | {responder} | {duration} | {self._BUCKET_LABELS.get(e.bucket, e.bucket)} |"
                )
            if timeout_total > len(timeout_events):
                lines.append(f"\n_...及其余 {timeout_total - len(timeout_events)} 条，详见前端页面_")
        lines.append("")

        return "\n".join(lines)
