#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告编排服务 — 意图分类过滤 + 配对落库 + 6 维 LLM 分析 + 行为聚合

import hashlib
import json
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from typing import Any, Dict, List, Optional, Set, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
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
from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.chat_analysis_report import ChatAnalysisReportRepository, DEFAULT_TOP_N
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.department import DepartmentRepository
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.repositories.wecom_user import WecomExternalUserRepository
from app.services.chat_analysis_pairing import PairingEvent, ReplyPairingService
from app.services.room_service import map_roomid_to_owner_userid

# 企微推送暂未启用，保留 import 以便快速恢复（取消 process_date 内注释即可）
from app.services.wecom_notify_service import send_report_markdown  # noqa: F401
from utils.logger_setup import logger

MAX_RETRY_COUNT = 3
MAX_TRANSCRIPT_CHARS = 24000
CST = timezone(timedelta(hours=8))

# 时段定义：day=09:00-18:30，evening=18:30-21:00（上海时区）
TIME_SLOTS: Dict[str, Tuple[int, int]] = {
    "day": (9, 0, 18, 30),
    "evening": (18, 30, 21, 0),
}
SLOT_LABELS: Dict[str, str] = {"day": "白天(09:00-18:30)", "evening": "晚间(18:30-21:00)"}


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

    async def _invoke_json(self, system_prompt: str, user_prompt: str, payload_model: type) -> Any:
        """调用 LLM 并按 payload_model 解析 JSON。"""
        response = await get_llm().ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
        content = (
            response.content if isinstance(response.content, str) else json.dumps(response.content, ensure_ascii=False)
        )
        return payload_model.model_validate_json(content)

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

    def _chunks_multi(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> List[List[Tuple[str, str, List[Dict[str, Any]]]]]:
        """按合并 transcript 字符预算把"群"切成多块（群内消息不跨块）。"""
        chunks: List[List[Tuple[str, str, List[Dict[str, Any]]]]] = []
        current: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        size = 0
        for group in groups:
            text, _ = self._format_multi_group_transcript([group])
            group_size = len(text) + 1
            if current and size + group_size > MAX_TRANSCRIPT_CHARS:
                chunks.append(current)
                current = []
                size = 0
            current.append(group)
            size += group_size
        if current:
            chunks.append(current)
        return chunks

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

    # ---------------- 0. 消息意图分类（收尾话术过滤）----------------

    def _format_customer_messages_for_intent(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> Tuple[str, set]:
        """渲染仅含客户消息的文本（供意图分类），返回 (text, 客户 msgid 集合)。"""
        lines: List[str] = []
        valid: set = set()
        for roomid, room_name, msgs in groups:
            cust_msgs = [m for m in msgs if int(m.get("sender_type") or 0) == 3]
            if not cust_msgs:
                continue
            lines.append(f"===== 群: {room_name or roomid} =====")
            for m in cust_msgs:
                valid.add(m["msgid"])
                content = (m.get("content") or "")[:120]
                lines.append(f"[{m['msgid']}] {content}")
            lines.append("")
        return "\n".join(lines), valid

    async def _classify_message_intents(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> Set[str]:
        """
        LLM 分类客户消息意图，返回应从配对中排除的 msgid 集合（acknowledgment + noise）。
        失败时返回空集（不过滤）。
        """
        non_empty = [g for g in groups if any(int(m.get("sender_type") or 0) == 3 for m in g[2])]
        if not non_empty:
            return set()
        text, valid = self._format_customer_messages_for_intent(non_empty)
        if not text:
            return set()
        try:
            result = await self._invoke_json(
                SYSTEM_PROMPT, f"{INTENT_CLASSIFY_PROMPT}\n\n{text}", IntentClassificationResult
            )
            exclude: Set[str] = set()
            for item in result.items:
                if item.msgid in valid and item.intent in ("acknowledgment", "noise"):
                    exclude.add(item.msgid)
            logger.info("意图分类完成：排除 {} 条收尾/噪声消息（共 {} 条客户消息）", len(exclude), len(valid))
            return exclude
        except Exception as exc:
            logger.opt(exception=True).warning(
                "意图分类失败，跳过过滤: error_type={} error={}", type(exc).__name__, str(exc)
            )
            return set()

    # ---------------- 1-6 六维分析 ----------------

    async def _analyze_demand(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> DemandAnalysisResult:
        """诉求内容分析（主题 + 5 类诉求 + 高频问题）。"""
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return DemandAnalysisResult()
        chunks = self._chunks_multi(non_empty)
        topics_all: List[DemandTopic] = []
        demands_all: List[Any] = []
        top_qs_all: List[Any] = []
        all_valid: set = set()
        for chunk in chunks:
            transcript, valid = self._format_multi_group_transcript(chunk)
            all_valid |= valid
            try:
                r = await self._invoke_json(SYSTEM_PROMPT, f"{DEMAND_PROMPT}\n\n{transcript}", DemandAnalysisResult)
                topics_all.extend(self._filter_evidence(r.topics, valid))
                demands_all.extend(self._filter_evidence(r.demands, valid))
                top_qs_all.extend(self._filter_evidence(r.top_questions, valid))
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "诉求内容分析分块失败: error_type={} error={}", type(exc).__name__, str(exc)
                )
        # 跨块合并主题
        if len(chunks) > 1:
            topics_all = await self._consolidate_topics([[t] for t in topics_all], all_valid)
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
        payload = json.dumps([[t.model_dump() for t in topics] for topics in partial_topics], ensure_ascii=False)
        try:
            r = await self._invoke_json(SYSTEM_PROMPT, f"{CONSOLIDATION_PROMPT}\n\n{payload}", DemandAnalysisResult)
            return self._filter_evidence(r.topics, all_valid_ids)
        except Exception as exc:
            logger.opt(exception=True).warning(
                "主题合并失败，退化为去重拼接: error_type={} error={}", type(exc).__name__, str(exc)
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
        """客户情绪分析（LLM 输出后补客户名/群名，供前端跳转）。"""
        result = await self._run_dimension(groups, SENTIMENT_PROMPT, SentimentAnalysisResult, "items")
        # 用 LLM 输出的 customer_wx_user_id / roomid 反查名称补齐
        roomids = list({it.roomid for it in result.items if it.roomid})
        customer_ids = list({it.customer_wx_user_id for it in result.items if it.customer_wx_user_id})
        room_name_map = await RoomRepository(self.db).map_roomid_to_room_name(roomids) if roomids else {}
        customer_map = (
            await WecomExternalUserRepository(self.db).batch_get_by_wx_user_ids(customer_ids) if customer_ids else {}
        )
        for it in result.items:
            if it.roomid and not it.room_name:
                it.room_name = room_name_map.get(it.roomid)
            if it.customer_wx_user_id and not it.customer_name:
                it.customer_name = getattr(customer_map.get(it.customer_wx_user_id), "name", None)
        return result

    async def _analyze_service_quality(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> ServiceQualityResult:
        """服务效果分析。"""
        return await self._run_dimension(groups, SERVICE_QUALITY_PROMPT, ServiceQualityResult, "issues")

    async def _analyze_product_issues(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> ProductIssuesResult:
        """产品/活动问题分析。"""
        return await self._run_dimension(groups, PRODUCT_ISSUES_PROMPT, ProductIssuesResult, "items")

    async def _analyze_risk(self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> RiskAnalysisResult:
        """社群风险分析。"""
        return await self._run_dimension(groups, RISK_PROMPT, RiskAnalysisResult, "items")

    async def _analyze_segmentation(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> CustomerSegmentationResult:
        """客户分层画像（无证据校验，按客户聚合）。"""
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return CustomerSegmentationResult()
        chunks = self._chunks_multi(non_empty)
        collected: List[CustomerSegment] = []
        for chunk in chunks:
            transcript, _ = self._format_multi_group_transcript(chunk)
            try:
                r = await self._invoke_json(
                    SYSTEM_PROMPT, f"{SEGMENTATION_PROMPT}\n\n{transcript}", CustomerSegmentationResult
                )
                collected.extend(r.items)
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "客户分层分析分块失败: error_type={} error={}", type(exc).__name__, str(exc)
                )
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
        """通用六维分析执行器：跨群打包，分块时拼接，证据校验。"""
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return model()
        chunks = self._chunks_multi(non_empty)
        merged_items: List[Any] = []
        base: Any = None
        all_valid: set = set()
        for chunk_index, chunk in enumerate(chunks, start=1):
            transcript, valid = self._format_multi_group_transcript(chunk)
            all_valid |= valid
            started_at = monotonic()
            logger.info(
                "LLM 分块开始 date={} slot={} dimension={} chunk={}/{} input_chars={}",
                self._report_date,
                self._time_slot,
                model.__name__,
                chunk_index,
                len(chunks),
                len(transcript),
            )
            try:
                r = await self._invoke_json(SYSTEM_PROMPT, f"{prompt}\n\n{transcript}", model)
                logger.info(
                    "LLM 分块完成 date={} slot={} dimension={} chunk={}/{} input_chars={} elapsed_seconds={:.3f}",
                    self._report_date,
                    self._time_slot,
                    model.__name__,
                    chunk_index,
                    len(chunks),
                    len(transcript),
                    monotonic() - started_at,
                )
                if base is None:
                    base = r
                # 合并 list_field
                merged_items.extend(getattr(r, list_field) or [])
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "LLM 分块失败 date={} slot={} dimension={} chunk={}/{} input_chars={} elapsed_seconds={:.3f} error_type={} error={}",
                    self._report_date,
                    self._time_slot,
                    model.__name__,
                    chunk_index,
                    len(chunks),
                    len(transcript),
                    monotonic() - started_at,
                    type(exc).__name__,
                    str(exc),
                )
        if base is None:
            return model()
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
            "customer_active_layers": {"active": active, "regular": regular, "lurker": lurker},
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
        bindings_map: Optional[Dict[str, str]] = None,
    ) -> Tuple[List[ChatAnalysisReplyEvent], Dict[str, Any]]:
        """
        对每个群跑配对算法（排除收尾话术、按 slot 窗口过滤、绑定群只认绑定员工），拼装 ORM 事件。

        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :param bindings_map: roomid → 绑定员工 wx_user_id（仅绑定群传非空 set）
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

        events: List[ChatAnalysisReplyEvent] = []
        for roomid, room_name, msgs in groups:
            # 过滤掉被意图分类标记为 acknowledgment/noise 的客户消息
            filtered = [m for m in msgs if m["msgid"] not in exclude_msgids]
            # 绑定群：只认绑定员工的回复
            bound_uid = bindings_map.get(roomid) if bindings_map else None
            bound_set = {bound_uid} if bound_uid else None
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
        :param time_slot: day / evening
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
        groups_raw: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        for rec in records:
            msgs = self.normalize_messages(rec.messages_json or [])
            groups_raw.append((rec.roomid, rec.room_name or "", msgs))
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
                    intent_summary = {"excluded_msgids": list(exclude_msgids), "excluded_count": len(exclude_msgids)}
                except Exception as exc:
                    last_error = type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "意图分类异常: error_type={} error={}", type(exc).__name__, str(exc)
                    )

            # 0.1 加载群负责人（绑定的群只考核负责人回复）
            roomids = [r.roomid for r in records]
            bindings_map = await map_roomid_to_owner_userid(self.db, roomids)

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
                    logger.info("LLM 分析限定为消息最多的 {} 个群（共 {} 群）", len(groups_for_llm), len(groups_raw))
                try:
                    demand_result = await self._analyze_demand(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "诉求内容分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )
                try:
                    sentiment_result = await self._analyze_sentiment(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "情绪分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )
                try:
                    service_result = await self._analyze_service_quality(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "服务效果分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )
                try:
                    product_result = await self._analyze_product_issues(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "产品问题分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )
                try:
                    risk_result = await self._analyze_risk(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "社群风险分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )
                try:
                    segmentation_result = await self._analyze_segmentation(groups_for_llm)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "客户分层分析失败: error_type={} error={}", type(exc).__name__, str(exc)
                    )

            # 4. KPI / 员工时效 / 客户咨询量从事件表 SQL 聚合（按 time_slot 过滤）
            overview = await self.repository.aggregate_overview(report_date, time_slot)
            staff_timeliness = await self.repository.aggregate_staff_timeliness(report_date, time_slot)
            customer_volume = await self.repository.aggregate_customer_volume(report_date, time_slot, DEFAULT_TOP_N)

            staffs = staff_timeliness["staffs"]
            dept_ids = {staff["department_id"] for staff in staffs if staff["department_id"] is not None}
            dept_name_map = await self._map_department_names(list(dept_ids))
            departments, unassigned_department_staffs = self._group_staff_by_department(staffs, dept_name_map)

            # 5. 写回各 JSON 字段
            report.overview_json = overview
            report.staff_snapshot_json = {
                "coverage": staff_timeliness["coverage"],
                "departments": departments,
                "unassigned_department_staffs": unassigned_department_staffs,
                "unmatched_responders": staff_timeliness["unmatched_responders"],
            }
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
                        "Markdown 生成失败: error_type={} error={}", type(exc).__name__, str(exc)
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
                report_date, slot, skip_llm=skip_llm, max_llm_rooms=max_llm_rooms, markdown=markdown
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
    _BUCKET_ORDER_MD: Tuple[str, ...] = ("under_1", "1_5", "5_15", "15_30", "over_30", "unanswered")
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
            lines += ["| 类别 | 诉求 | 说明 |", "|---|---|---|"]
            for d in demands:
                lines.append(f"| {cat_labels.get(d.category, d.category)} | {d.title} | {d.detail} |")
            lines.append("")

        # 四、客户情绪
        lines.append("## 四、客户情绪分析")
        summ = sentiment_result.summary
        lines.append(
            f"- 正向 **{summ.positive_count}** / 中性 **{summ.neutral_count}** / 负向 **{summ.negative_count}**（高烈度 **{summ.high_intensity_negative}**）"
        )
        if sentiment_result.items:
            lines += ["", "| 极性 | 烈度 | 客户 | 群 | 内容摘要 |", "|---|---|---|---|---|"]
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
            lines += ["| 类别 | 问题 | 建议 | 严重度 |", "|---|---|---|---|"]
            for p in product_result.items:
                lines.append(f"| {kind_labels.get(p.kind, p.kind)} | {p.title} | {p.detail} | {p.severity} |")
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
