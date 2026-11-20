#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告编排服务 — 意图分类过滤 + 配对落库 + 4 维 LLM 分析 + 行为聚合

import asyncio
import hashlib
import json
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.chat_analysis_report.invoker import (
    UsageTracker,
    invoke_json,
    map_invoke,
    split_transcript,
)
from app.agents.chat_analysis_report.prompts import (
    CONSOLIDATION_PROMPT,
    INTENT_CLASSIFY_PROMPT,
    ISSUE_VIEW_BATCH_PROMPT,
    MINUTES_COMMENT_PROMPT,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_customer_view_batch_prompt,
    build_merged_view_batch_prompt,
)
from app.agents.chat_analysis_report.schemas import (
    CustomerViewBatchResult,
    DayViewBatchResult,
    DemandAnalysisResult,
    DemandQuestion,
    DemandTopic,
    IntentClassificationResult,
    IssueViewBatchResult,
    MinutesCommentItem,
    MinutesCommentResult,
    ProductIssuesResult,
    RequirementAnalysisResult,
    RequirementCustomerRef,
    RequirementItem,
    ServiceQualityResult,
)
from app.agents.llm import get_llm
from app.core.config import settings
from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.binding_group import ResponderResolution
from app.repositories.chat_analysis_report import (
    DEFAULT_TOP_N,
    ChatAnalysisReportRepository,
)
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.department import DepartmentRepository
from app.repositories.implementation_group import ImplementationGroupRepository
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.repositories.wecom_user import WecomExternalUserRepository
from app.services.attribution_strategy import (
    MODE_EXCLUSIVE,
    MODE_SHARED,
    AttributionEvent,
    AttributionStrategyFactory,
)
from app.services.chat_analysis_pairing import PairingEvent, ReplyPairingService
from app.services.message_filters import drop_notice_messages, is_notice_message
from app.services.minutes_parser import MINUTES_TYPE_IMPLEMENTATION, split_sections
from app.services.minutes_source import (
    MINUTES_TYPE_LABELS,
    RawMinutesEntry,
    collect_wecom_group_minutes,
)
from app.services.reply_timeout_rules import resolve_report_threshold_seconds
from app.services.room_service import map_roomid_to_bound_responders
from app.services.system_config_service import SystemConfigService
from app.services.timeout_specification import TimeoutSpecification
from utils.logger_setup import logger

MAX_RETRY_COUNT = 3
# 意图分类单 chunk 最多容纳的客户消息条数。
# 按消息条数（而非字符数）切分：意图分类输出复杂度随条数线性增长。
# v4 起输出仅 msgid(短编号)+intent 枚举（无 reason），单块体积约减半，
# 块上限由 50 回调到 80（配合逐项容错解析 + 二分重试兜底）。
INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK = 80
# 意图预过滤短文本长度上限：≤该长度且命中收尾词表直接归 acknowledgment，不送 LLM
INTENT_PREFILTER_MAX_CHARS = 8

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
    # month 为月报存储/展示槽（整月一整份，不参与 TIME_SLOTS 配对窗口）
    "month": "月报（整月）",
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


class _TranscriptCodec:
    """
    msgid ↔ 短编号编解码器（date 级构建）。

    transcript 与意图分类输入用短编号（m1、m2…）替代 44 字符长数字 msgid，
    压缩输入/输出双侧 token，并消灭模型抄写长数字串的错位类解析失败；
    LLM 返回的短编号经 ``decode`` 回映射为真实 msgid。decode 幂等：
    入参本身是真实 msgid 时原样返回（模型偶尔回写真实 id 时不出错）。
    """

    def __init__(self) -> None:
        self._forward: Dict[str, str] = {}
        self._backward: Dict[str, str] = {}
        self._counter: int = 0

    def assign(self, msgid: str) -> str:
        """
        为 msgid 分配稳定短码（首见分配、后续复用）。

        :param msgid: 真实消息 ID
        :type msgid: str
        :return: 短编号（如 m1、m27）
        :rtype: str
        """
        code = self._forward.get(msgid)
        if code is not None:
            return code
        self._counter += 1
        code = f"m{self._counter}"
        self._forward[msgid] = code
        self._backward[code] = msgid
        return code

    def decode(self, value: str) -> Optional[str]:
        """
        短编号 → 真实 msgid。

        :param value: LLM 返回的消息引用（短编号或真实 msgid）
        :type value: str
        :return: 真实 msgid；未知引用返回 None
        :rtype: Optional[str]
        """
        mapped = self._backward.get(value)
        if mapped is not None:
            return mapped
        if value in self._forward:
            return value
        return None


@dataclass
class DateLLMContext:
    """
    date 级 LLM 分析上下文：意图分类与四维分析对全天消息只计算一次，三个时段报告复用。

    :param records: 全天群日记录（含 roomid/room_name/messages_json）
    :param exclude_msgids: 意图排除集（确定性收尾话术 ∪ LLM 意图分类；msgid 级、时段无关）
    :param intent_summary: 意图分类摘要（落库 intent_classification_json）
    :param requirement_result: 需求分析清单结果
    :param demand_result: 诉求内容分析结果
    :param service_result: 服务效果分析结果
    :param product_result: 产品/活动问题结果
    :param model_name: 生成模型名快照
    :param last_error: date 级 LLM 阶段异常类型（无异常为 None；槽位落库时透传到 last_error 字段）
    """

    records: List[Any]
    exclude_msgids: Set[str]
    intent_summary: Dict[str, Any]
    requirement_result: RequirementAnalysisResult
    demand_result: DemandAnalysisResult
    service_result: ServiceQualityResult
    product_result: ProductIssuesResult
    model_name: Optional[str] = None
    last_error: Optional[str] = None


class ChatAnalysisReportService:
    """聊天分析报告编排：意图分类过滤、配对落库、3 维 LLM 分析、行为聚合。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ChatAnalysisReportRepository(db)
        self.pairing = ReplyPairingService()
        self._report_date: Optional[date] = None
        self._time_slot: Optional[str] = None
        self._usage_tracker: UsageTracker = UsageTracker()
        self._ack_words: Set[str] = set(settings.CHAT_ANALYSIS_INTENT_ACK_WORDS)

    # ---------------- 源数据 ----------------

    async def _load_group_records(self, report_date: date) -> List[Any]:
        """加载某日采集成功的全部群日记录（走 ChatRecordRepository）。"""
        return await ChatRecordRepository(self.db).list_completed_by_date(report_date)

    def _build_groups_raw(self, records: List[Any]) -> Tuple[List[Tuple[str, str, List[Dict[str, Any]]]], int, int]:
        """
        从群日记录构建规整后的多群消息列表（normalize → 通知标识过滤 → 连续爆发去重）。

        :param records: 群日记录列表
        :return: (groups, 通知标识丢弃条数, 爆发去重丢弃条数)
        :rtype: Tuple[List[Tuple[str, str, List[Dict[str, Any]]]], int, int]
        """
        burst_threshold = settings.CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD
        groups: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        dropped_notices = 0
        dropped_bursts = 0
        for rec in records:
            normalized = self.normalize_messages(rec.messages_json or [])
            filtered_notices = self._drop_notice_messages(normalized)
            dropped_notices += len(normalized) - len(filtered_notices)
            deduped = self._dedup_bursts(filtered_notices, burst_threshold)
            dropped_bursts += len(filtered_notices) - len(deduped)
            groups.append((rec.roomid, rec.room_name or "", deduped))
        return groups, dropped_notices, dropped_bursts

    @staticmethod
    def _build_transcript_codec(groups: List[Tuple[str, str, List[Dict[str, Any]]]]) -> _TranscriptCodec:
        """
        按消息顺序为全部 msgid 构建短编号编解码器（同一次报告生成周期内稳定）。

        :param groups: 多群消息列表
        :return: 编解码器
        :rtype: _TranscriptCodec
        """
        codec = _TranscriptCodec()
        for _, _, msgs in groups:
            for m in msgs:
                msgid = str(m.get("msgid") or "")
                if msgid:
                    codec.assign(msgid)
        return codec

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

    # 配对/统计口径版本：口径变更时递增使存量报告指纹失效（已 succeeded 的报告也会按新口径重算）。
    # v2: timeout-any-staff-reply —— 任一员工回复即结束等待 + 绑定群替回回合剔除。
    PAIRING_LOGIC_VERSION = 2

    def source_fingerprint(self, groups: List[Tuple[str, List[Dict[str, Any]]]]) -> str:
        """基于 (roomid, messages) 列表与配对口径版本计算稳定 SHA-256 指纹。"""
        payload = json.dumps(
            {
                "v": self.PAIRING_LOGIC_VERSION,
                "groups": [{"roomid": roomid, "messages": msgs} for roomid, msgs in groups],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _filter_evidence(self, items: List[Any], valid_ids: set) -> List[Any]:
        """移除没有真实证据的条目（就地修改 evidence_message_ids）。"""
        result = []
        for item in items:
            ids = [i for i in getattr(item, "evidence_message_ids", []) if i in valid_ids]
            item.evidence_message_ids = ids
            if ids:
                result.append(item)
        return result

    def _format_multi_group_transcript(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]], codec: Optional[_TranscriptCodec] = None
    ) -> Tuple[str, set]:
        """
        渲染多群合并 transcript（带群分隔标记）。

        :param groups: 多群消息列表 (roomid, room_name, msgs)
        :param codec: 短编号编解码器；传入时 transcript 用短编号替代 msgid（valid 集合仍为真实 msgid）
        :return: (text, 全部合法 msgid 集合)
        :rtype: Tuple[str, set]
        """
        lines: List[str] = []
        valid: set = set()
        for roomid, room_name, msgs in groups:
            if not msgs:
                continue
            lines.append(f"===== 群: {room_name or roomid} ({roomid}) =====")
            for item in msgs:
                valid.add(item["msgid"])
                msgid_ref = codec.assign(item["msgid"]) if codec is not None else item["msgid"]
                lines.append(
                    f"[{msgid_ref}] {item['msgtime']} "
                    f"{item.get('from_user_name') or item.get('from_user') or '未知'}"
                    f"({item['sender_type']}): {item['content']}"
                )
            lines.append("")
        return "\n".join(lines), valid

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
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]], codec: Optional[_TranscriptCodec] = None
    ) -> Tuple[List[str], Set[str]]:
        """
        渲染仅含客户消息的文本，并按消息条数打包成多个 chunk。

        每个 chunk 最多容纳 ``INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`` 条客户消息。
        当某群消息跨越两个 chunk 时，新 chunk 开头会重新 emit 该群的群头，
        保证模型能看到每条消息所属群。

        设计理由：意图分类的 LLM 输出条目数与输入消息条数 1:1，按字符切分会导致
        单 chunk 仍含 100+ 条 → 输出 ~10KB → DeepSeek json_mode 在长输出下偶发漏引号。
        按消息条数切分把单次输出控制在稳定体量；短编号（codec）进一步压缩双侧 token。

        :param groups: 多群消息列表 (roomid, room_name, msgs)
        :param codec: 短编号编解码器；传入时 chunk 内用短编号替代 msgid（valid 集合仍为真实 msgid）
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
                msgid_ref = codec.assign(m["msgid"]) if codec is not None else m["msgid"]
                content = (m.get("content") or "")[:120]
                current_lines.append(f"[{msgid_ref}] {content}")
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

    def _intent_prefilter_label(self, message: Dict[str, Any]) -> Optional[str]:
        """
        确定性意图预过滤（CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED）。

        :param message: 消息字典
        :type message: Dict[str, Any]
        :return: 命中返回 "acknowledgment" / "noise"（直接排除、不送 LLM）；未命中 None
        :rtype: Optional[str]
        """
        if not settings.CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED:
            return None
        content = unicodedata.normalize("NFKC", str(message.get("content") or "")).strip()
        if content in ("", "【图片】"):
            return "noise"
        if len(content) <= INTENT_PREFILTER_MAX_CHARS and content in self._ack_words:
            return "acknowledgment"
        return None

    async def _classify_message_intents(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]], codec: Optional[_TranscriptCodec] = None
    ) -> Set[str]:
        """
        分类客户消息意图，返回应从配对中排除的 msgid 集合（acknowledgment + noise）。

        确定性预过滤命中的消息直接排除（不送 LLM）；其余打包送 LLM 意图分类，
        结果短编号回映射为真实 msgid。LLM 失败时返回预过滤集合（不过滤其余）。

        :param groups: 多群消息列表
        :param codec: 短编号编解码器（date 级构建；None 时用真实 msgid）
        :return: 应排除的 msgid 集合
        :rtype: Set[str]
        """
        non_empty = [g for g in groups if any(int(m.get("sender_type") or 0) == 3 for m in g[2])]
        if not non_empty:
            return set()
        # 确定性预过滤：命中的客户消息直接排除，不进入 LLM 打包
        direct_exclude: Set[str] = set()
        llm_groups: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        for roomid, room_name, msgs in non_empty:
            kept = []
            for m in msgs:
                if int(m.get("sender_type") or 0) != 3:
                    kept.append(m)
                    continue
                if self._intent_prefilter_label(m) is not None:
                    direct_exclude.add(m["msgid"])
                else:
                    kept.append(m)
            llm_groups.append((roomid, room_name, kept))
        if direct_exclude:
            logger.info("意图预过滤直接排除 {} 条收尾/占位消息（不送 LLM）", len(direct_exclude))
        chunks_text, valid = self._pack_customer_messages_for_intent(llm_groups, codec)
        if not chunks_text:
            return direct_exclude
        try:
            results = await map_invoke(
                INTENT_CLASSIFY_PROMPT,
                IntentClassificationResult,
                chunks_text,
                "IntentClassificationResult",
                report_date=self._report_date,
                time_slot=self._time_slot,
                usage_tracker=self._usage_tracker,
            )
        except Exception as exc:
            logger.opt(exception=True).warning(
                "意图分类失败，跳过过滤: error_type={} error={}",
                type(exc).__name__,
                str(exc),
            )
            return direct_exclude
        exclude: Set[str] = set(direct_exclude)
        unknown_refs = 0
        for result in results:
            for item in result.items:
                if codec is not None:
                    real = codec.decode(item.msgid)
                    if real is None:
                        unknown_refs += 1
                        continue
                    item.msgid = real
                if item.msgid in valid and item.intent in ("acknowledgment", "noise"):
                    exclude.add(item.msgid)
        if unknown_refs:
            logger.warning("意图分类结果含未知短编号引用，已剔除 {} 条", unknown_refs)
        logger.info(
            "意图分类完成：排除 {} 条收尾/噪声消息（LLM 分类 {} 条，预过滤直接排除 {} 条）",
            len(exclude),
            len(valid),
            len(direct_exclude),
        )
        return exclude

    # ---------------- 1-4 四维分析（两批合并调用）----------------

    async def _analyze_dimensions(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]], codec: Optional[_TranscriptCodec] = None
    ) -> Tuple[
        RequirementAnalysisResult,
        DemandAnalysisResult,
        ServiceQualityResult,
        ProductIssuesResult,
    ]:
        """
        四维分析合并执行：同一份 transcript 切块后调用 LLM。

        - 默认两批并行：批 A（客户视角）CustomerViewBatchResult + 批 B（问题视角）IssueViewBatchResult
        - ``CHAT_ANALYSIS_MERGE_BATCHES=true`` 时合为单批 DayViewBatchResult（省一份 transcript 输入）
        - 需求清单按部门组枚举注入 prompt；条目做优先级/组规整 + 多客户来源回填
        - 诉求分析做跨块主题合并 + 诉求条目来源回填；与需求清单各自独立 try，互不阻塞
        - 批内全部 chunk 失败时该批输出空模型；两批互不影响

        :param groups: 多群消息列表 (roomid, room_name, msgs)
        :param codec: 短编号编解码器（传入时 transcript 用短编号，结果回映射真实 msgid）
        :return: (需求清单, 诉求内容, 服务效果, 产品问题) 四个维度结果
        :rtype: Tuple[RequirementAnalysisResult, DemandAnalysisResult, ServiceQualityResult, ProductIssuesResult]
        """
        non_empty = [g for g in groups if g[2]]
        if not non_empty:
            return (
                RequirementAnalysisResult(),
                DemandAnalysisResult(),
                ServiceQualityResult(),
                ProductIssuesResult(),
            )
        group_names = [d.name for d in await DepartmentRepository(self.db).list_active()]
        full_transcript, all_valid = self._format_multi_group_transcript(non_empty, codec)
        chunks_text = split_transcript(full_transcript)
        logger.info(
            "LLM 分块开始 date={} slot={} dimension=DimensionBatches chunks={} input_chars={}",
            self._report_date,
            self._time_slot,
            len(chunks_text),
            len(full_transcript),
        )
        if settings.CHAT_ANALYSIS_MERGE_BATCHES:
            merged_results = await map_invoke(
                build_merged_view_batch_prompt(group_names),
                DayViewBatchResult,
                chunks_text,
                "DayViewBatchResult",
                report_date=self._report_date,
                time_slot=self._time_slot,
                usage_tracker=self._usage_tracker,
            )
            results_a = [CustomerViewBatchResult(requirement=m.requirement, demand=m.demand) for m in merged_results]
            results_b = [
                IssueViewBatchResult(service_quality=m.service_quality, product_issues=m.product_issues)
                for m in merged_results
            ]
        else:
            results_a, results_b = await asyncio.gather(
                map_invoke(
                    build_customer_view_batch_prompt(group_names),
                    CustomerViewBatchResult,
                    chunks_text,
                    "CustomerViewBatchResult",
                    report_date=self._report_date,
                    time_slot=self._time_slot,
                    usage_tracker=self._usage_tracker,
                ),
                map_invoke(
                    ISSUE_VIEW_BATCH_PROMPT,
                    IssueViewBatchResult,
                    chunks_text,
                    "IssueViewBatchResult",
                    report_date=self._report_date,
                    time_slot=self._time_slot,
                    usage_tracker=self._usage_tracker,
                ),
            )
        if codec is not None:
            self._decode_batch_evidence(results_a, results_b, codec)
        requirement_result: RequirementAnalysisResult = RequirementAnalysisResult()
        if results_a:
            try:
                items_all: List[RequirementItem] = []
                for r in results_a:
                    items_all.extend(self._filter_evidence(r.requirement.items, all_valid))
                # 优先级/组枚举规整（跨块不合并，组内排序展示）
                self._normalize_requirement_items(items_all, set(group_names) | {"待定"})
                # 需求条目从证据反查多客户来源并补名称
                await self._resolve_requirement_customers(items_all, non_empty)
                requirement_result = RequirementAnalysisResult(items=items_all)
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "客户视角批（需求清单）reduce 失败，输出空结果: error_type={} error={}",
                    type(exc).__name__,
                    str(exc),
                )
                requirement_result = RequirementAnalysisResult()
        demand_result: DemandAnalysisResult = DemandAnalysisResult()
        if results_a:
            try:
                topics_all: List[DemandTopic] = []
                demands_all: List[Any] = []
                top_qs_all: List[Any] = []
                for r in results_a:
                    topics_all.extend(self._filter_evidence(r.demand.topics, all_valid))
                    demands_all.extend(self._filter_evidence(r.demand.demands, all_valid))
                    top_qs_all.extend(self._filter_evidence(r.demand.top_questions, all_valid))
                # 跨块主题合并
                if len(chunks_text) > 1:
                    topics_all = await self._consolidate_topics([[t] for t in topics_all], all_valid)
                # 跨块高频问题合并（同文本聚合 count，按 count 降序截断 TOP 8）
                top_qs_all = self._merge_top_questions(top_qs_all)
                # 诉求分类条目从证据反查群/客户并补名称
                self._resolve_source_from_evidence(demands_all, non_empty)
                await self._backfill_source_names(demands_all)
                demand_result = DemandAnalysisResult(topics=topics_all, demands=demands_all, top_questions=top_qs_all)
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "客户视角批（诉求内容）reduce 失败，输出空结果: error_type={} error={}",
                    type(exc).__name__,
                    str(exc),
                )
                demand_result = DemandAnalysisResult()
        service_result: ServiceQualityResult = ServiceQualityResult()
        product_result: ProductIssuesResult = ProductIssuesResult()
        if results_b:
            try:
                service_issues: List[Any] = []
                product_items: List[Any] = []
                for r in results_b:
                    service_issues.extend(self._filter_evidence(r.service_quality.issues, all_valid))
                    product_items.extend(self._filter_evidence(r.product_issues.items, all_valid))
                self._resolve_source_from_evidence(product_items, non_empty)
                await self._backfill_source_names(product_items)
                # 汇总字段（解决率）取首块，条目列表用全量合并结果
                service_result = results_b[0].service_quality.model_copy(deep=True)
                service_result.issues = service_issues
                product_result = ProductIssuesResult(items=product_items)
            except Exception as exc:
                logger.opt(exception=True).warning(
                    "问题视角批（服务效果/产品问题）reduce 失败，两维度输出空结果: error_type={} error={}",
                    type(exc).__name__,
                    str(exc),
                )
                service_result, product_result = ServiceQualityResult(), ProductIssuesResult()
        return (
            requirement_result,
            demand_result,
            service_result,
            product_result,
        )

    @staticmethod
    def _normalize_requirement_items(items: List[RequirementItem], valid_groups: Set[str]) -> None:
        """
        需求条目规整（就地修改）：优先级归一为 P1/P2/P3（非法降为 P3）、组不在枚举内归「待定」。

        :param items: 需求条目列表
        :type items: List[RequirementItem]
        :param valid_groups: 合法组名集合（活跃部门 ∪ 待定）
        :type valid_groups: Set[str]
        :return: None
        :rtype: None
        """
        for item in items:
            priority = str(item.priority or "").strip().upper()
            item.priority = priority if priority in ("P1", "P2", "P3") else "P3"
            item.module = str(item.module or "").strip()
            group = str(item.group or "").strip()
            item.group = group if group in valid_groups else "待定"
            item.issue_summary = str(item.issue_summary or "").strip()
            item.requirement = str(item.requirement or "").strip()

    # 单条需求项最多回填的来源客户数（与展示层客户标签上限一致）
    REQUIREMENT_MAX_CUSTOMERS = 6

    async def _resolve_requirement_customers(
        self, items: List[RequirementItem], groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> None:
        """
        从需求条目已校验的 evidence_message_ids 反查多客户来源（就地覆盖，不信任 LLM 预填值）。

        每条需求收集去重后的 (roomid, customer_wx_user_id) 对（上限 ``REQUIREMENT_MAX_CUSTOMERS``），
        再批量补齐 room_name / customer_name。

        :param items: 需求条目列表
        :type items: List[RequirementItem]
        :param groups: 多群消息列表 (roomid, room_name, messages)
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :return: None
        :rtype: None
        """
        msg_index: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        for roomid, _room_name, msgs in groups:
            for m in msgs:
                msg_index[m["msgid"]] = (roomid, m)
        roomids = set()
        customer_ids = set()
        for item in items:
            seen: Set[Tuple[str, str]] = set()
            refs: List[RequirementCustomerRef] = []
            for msgid in item.evidence_message_ids or []:
                if len(refs) >= self.REQUIREMENT_MAX_CUSTOMERS:
                    break
                entry = msg_index.get(msgid)
                if not entry or int(entry[1].get("sender_type") or 0) != 3:
                    continue
                customer_wx_user_id = str(entry[1].get("from_user") or "") or None
                key = (entry[0], customer_wx_user_id or "")
                if key in seen:
                    continue
                seen.add(key)
                refs.append(RequirementCustomerRef(roomid=entry[0], customer_wx_user_id=customer_wx_user_id))
                roomids.add(entry[0])
                if customer_wx_user_id:
                    customer_ids.add(customer_wx_user_id)
            item.customers = refs
        room_name_map = await RoomRepository(self.db).map_roomid_to_room_name(list(roomids)) if roomids else {}
        customer_map = (
            await WecomExternalUserRepository(self.db).batch_get_by_wx_user_ids(list(customer_ids))
            if customer_ids
            else {}
        )
        for item in items:
            for ref in item.customers:
                if ref.roomid:
                    ref.room_name = room_name_map.get(ref.roomid)
                if ref.customer_wx_user_id:
                    ref.customer_name = getattr(customer_map.get(ref.customer_wx_user_id), "name", None)

    def _build_requirement_payload(self, requirement_result: RequirementAnalysisResult) -> Dict[str, Any]:
        """
        把需求清单结果组装为落库/接口载荷：按组分组（待定置末，组内 P1→P3 排序）+ 服务端计算 summary。

        :param requirement_result: 需求清单 LLM 结果
        :type requirement_result: RequirementAnalysisResult
        :return: {groups: [{group_name, items: [...]}], summary: {group_count, item_count, p1_count, customer_count}}
        :rtype: Dict[str, Any]
        """
        priority_order = {"P1": 0, "P2": 1, "P3": 2}
        grouped: Dict[str, List[RequirementItem]] = {}
        for item in requirement_result.items:
            grouped.setdefault(item.group or "待定", []).append(item)
        group_names = sorted(name for name in grouped if name != "待定")
        if "待定" in grouped:
            group_names.append("待定")
        customer_keys: Set[Tuple[str, str]] = set()
        p1_count = 0
        groups_payload: List[Dict[str, Any]] = []
        for name in group_names:
            items = sorted(grouped[name], key=lambda it: priority_order.get(it.priority, 3))
            item_payloads: List[Dict[str, Any]] = []
            for item in items:
                if item.priority == "P1":
                    p1_count += 1
                customers = []
                for ref in item.customers:
                    key = (ref.roomid or "", ref.customer_name or ref.customer_wx_user_id or "")
                    if key[1]:
                        customer_keys.add(key)
                    customers.append(ref.model_dump())
                item_payloads.append(
                    {
                        "issue_summary": item.issue_summary,
                        "requirement": item.requirement,
                        "priority": item.priority,
                        "module": item.module,
                        "customers": customers,
                        "evidence_message_ids": item.evidence_message_ids,
                    }
                )
            groups_payload.append({"group_name": name, "items": item_payloads})
        return {
            "groups": groups_payload,
            "summary": {
                "group_count": len(groups_payload),
                "item_count": sum(len(g["items"]) for g in groups_payload),
                "p1_count": p1_count,
                "customer_count": len(customer_keys),
            },
        }

    @staticmethod
    def _decode_batch_evidence(results_a: List[Any], results_b: List[Any], codec: _TranscriptCodec) -> None:
        """
        批结果 evidence_message_ids 短编号回映射为真实 msgid（就地修改；未知引用剔除）。

        :param results_a: 客户视角批结果列表
        :param results_b: 问题视角批结果列表
        :param codec: 短编号编解码器
        :return: None
        :rtype: None
        """

        def _decode_ids(ids: Optional[List[str]]) -> List[str]:
            decoded = []
            for value in ids or []:
                real = codec.decode(value)
                if real is not None:
                    decoded.append(real)
            return decoded

        for result in results_a:
            for item in result.requirement.items:
                item.evidence_message_ids = _decode_ids(item.evidence_message_ids)
            for topic in result.demand.topics:
                topic.evidence_message_ids = _decode_ids(topic.evidence_message_ids)
            for demand in result.demand.demands:
                demand.evidence_message_ids = _decode_ids(demand.evidence_message_ids)
            for question in result.demand.top_questions:
                question.evidence_message_ids = _decode_ids(question.evidence_message_ids)
        for result in results_b:
            for issue in result.service_quality.issues:
                issue.evidence_message_ids = _decode_ids(issue.evidence_message_ids)
            for item in result.product_issues.items:
                item.evidence_message_ids = _decode_ids(item.evidence_message_ids)

    @staticmethod
    def _merge_top_questions(questions: List[DemandQuestion], top_n: int = 8) -> List[DemandQuestion]:
        """
        跨块高频问题确定性合并：同文本聚合 count、合并证据去重，按 count 降序截断 TOP N。

        与主题合并不同，问题文本相对具体，确定性合并零额外 LLM 成本且无幻觉风险；
        历史空壳条目（question 为空，2026-10 前落库）一并过滤。

        :param questions: 各 chunk 过滤证据后拼接的高频问题列表
        :type questions: List[DemandQuestion]
        :param top_n: 保留条数上限（与提示词口径一致）
        :type top_n: int
        :return: 合并去重排序截断后的高频问题列表
        :rtype: List[DemandQuestion]
        """
        merged: Dict[str, DemandQuestion] = {}
        for q in questions:
            key = q.question.strip()
            if not key:
                continue
            if key in merged:
                merged[key].count += q.count
                merged[key].evidence_message_ids = list(
                    dict.fromkeys(merged[key].evidence_message_ids + q.evidence_message_ids)
                )
            else:
                copied = q.model_copy(deep=True)
                copied.question = key
                merged[key] = copied
        return sorted(merged.values(), key=lambda q: q.count, reverse=True)[:top_n]

    async def _consolidate_topics(
        self, partial_topics: List[List[DemandTopic]], all_valid_ids: set
    ) -> List[DemandTopic]:
        """
        跨块主题合并：多块产出的主题分布片段经 LLM 合并为全局 TOP 主题。

        :param partial_topics: 各块的主题分布片段列表
        :type partial_topics: List[List[DemandTopic]]
        :param all_valid_ids: 全量合法 msgid 集合（合并结果证据过滤用）
        :type all_valid_ids: set
        :return: 合并后的主题列表；合并调用失败时退化为按主题词去重拼接
        :rtype: List[DemandTopic]
        """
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
            r = await invoke_json(
                SYSTEM_PROMPT,
                f"{CONSOLIDATION_PROMPT}\n\n{payload}",
                DemandAnalysisResult,
                usage_tracker=self._usage_tracker,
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

    # ── 实施纪要（spec: report-minutes-sections）──────────────────
    # 纪要点评单 chunk 最多条目数（控制单次输出体量，对齐意图分类按条切分经验）
    MINUTES_COMMENT_CHUNK_SIZE = 8

    async def _collect_minutes_entries(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]]
    ) -> Tuple[List[RawMinutesEntry], List[Tuple[Any, List[Any]]]]:
        """
        识别当日纪要原始条目（群聊来源，发送人限实施组成员并集）。

        :param groups: 报告窗口内群消息 [(roomid, room_name, messages)]
        :return: (条目列表（msgtime 升序、同日同内容已合并）, [(实施组, 成员列表)]（启用组）)
        :rtype: Tuple[List[RawMinutesEntry], List[Tuple[Any, List[Any]]]]
        """
        active_groups = await ImplementationGroupRepository(self.db).list_active_with_members()
        if not active_groups:
            return [], []
        member_wx = {s.wx_user_id for _, members in active_groups for s in members if s.wx_user_id}
        return collect_wecom_group_minutes(groups, member_wx), active_groups

    @staticmethod
    def _pack_minutes_chunk(entries: List[RawMinutesEntry]) -> str:
        """
        将一批纪要条目打包为点评 chunk 文本（[msgid] 标识 + 类型 + 四节原文）。

        :param entries: 条目列表（≤ MINUTES_COMMENT_CHUNK_SIZE）
        :return: chunk 文本
        :rtype: str
        """
        blocks: List[str] = []
        for entry in entries:
            sections = split_sections(entry.body)
            blocks.append(
                "\n".join(
                    [
                        f"[{entry.msgid}] 类型：{MINUTES_TYPE_LABELS.get(entry.minutes_type, entry.minutes_type)}",
                        f"【基本信息】{sections['base_info'] or '（空）'}",
                        f"【今日工作】{sections['today_work'] or '（空）'}",
                        f"【客户问题及方案】{sections['issues'] or '（空）'}",
                        f"【明日计划】{sections['tomorrow_plan'] or '（空）'}",
                    ]
                )
            )
        return "\n\n".join(blocks)

    async def _comment_minutes(self, entries: List[RawMinutesEntry]) -> Dict[str, MinutesCommentItem]:
        """
        date 级批量五段式点评（每 chunk ≤8 条，逐 chunk map_invoke 后按 msgid 合并）。

        点评失败降级为无点评（返回空映射）并记告警，MUST NOT 阻断报告生成。

        :param entries: 纪要条目列表
        :return: msgid → 五段式点评
        :rtype: Dict[str, MinutesCommentItem]
        """
        if not entries:
            return {}
        chunks = [
            entries[i : i + self.MINUTES_COMMENT_CHUNK_SIZE]
            for i in range(0, len(entries), self.MINUTES_COMMENT_CHUNK_SIZE)
        ]
        try:
            results = await map_invoke(
                MINUTES_COMMENT_PROMPT,
                MinutesCommentResult,
                [self._pack_minutes_chunk(chunk) for chunk in chunks],
                "MinutesCommentResult",
                report_date=self._report_date,
                time_slot=self._time_slot,
                usage_tracker=self._usage_tracker,
            )
        except Exception as exc:  # noqa: BLE001 — 点评降级不阻断
            logger.opt(exception=True).warning(
                "纪要点评批量调用失败，本日条目降级为无点评: error_type={} error={}",
                type(exc).__name__,
                str(exc),
            )
            return {}
        comments: Dict[str, MinutesCommentItem] = {}
        for result in results:
            for item in result.items:
                comments[item.msgid] = item
        return comments

    async def _compute_minutes(
        self, groups: List[Tuple[str, str, List[Dict[str, Any]]]], skip_llm: bool
    ) -> Tuple[Optional[Dict[str, Any]], Set[str]]:
        """
        组装纪要栏目 payload（day 槽承载）：来源识别 → 分节 → 五段点评合并 → 按实施组分块与零提交统计。

        :param groups: 报告窗口内群消息
        :param skip_llm: True 时跳过点评（月报/翻新通道零费用）
        :return: (payload（无条目时 None）, 纪要消息 msgid 集合（供配对与 LLM 输入排除）)
        :rtype: Tuple[Optional[Dict[str, Any]], Set[str]]
        """
        entries, active_groups = await self._collect_minutes_entries(groups)
        if not entries:
            return None, set()
        comments: Dict[str, MinutesCommentItem] = {} if skip_llm else await self._comment_minutes(entries)
        sender_wxs = sorted({e.sender_wx for e in entries})
        staff_map = await StaffRepository(self.db).map_active_by_wx_user_ids(sender_wxs)

        def _item(entry: RawMinutesEntry) -> Dict[str, Any]:
            sections = split_sections(entry.body)
            staff = staff_map.get(entry.sender_wx)
            comment = comments.get(entry.msgid)
            return {
                "type": entry.minutes_type,
                "type_label": MINUTES_TYPE_LABELS.get(entry.minutes_type, entry.minutes_type),
                "source": entry.source,
                "base_info": sections["base_info"],
                "today_work": sections["today_work"],
                "issues": sections["issues"],
                "tomorrow_plan": sections["tomorrow_plan"],
                "comment": comment.model_dump() if comment is not None else None,
                "room_name": entry.room_name,
                "msgtime": entry.msgtime,
                "staff_name": (getattr(staff, "name", None) or entry.sender_name or "-"),
                "dedup": entry.dedup,
            }

        groups_payload: List[Dict[str, Any]] = []
        zero_submission: List[Dict[str, Any]] = []
        entries_by_sender: Dict[str, List[RawMinutesEntry]] = {}
        for entry in entries:
            entries_by_sender.setdefault(entry.sender_wx, []).append(entry)
        for group, members in active_groups:
            member_payload: List[Dict[str, Any]] = []
            for staff in members:
                staff_entries = entries_by_sender.get(staff.wx_user_id) or []
                if not staff_entries:
                    zero_submission.append(
                        {
                            "group_id": group.id,
                            "group_name": group.name,
                            "staff_name": getattr(staff, "name", None) or staff.wx_user_id,
                            "wx_user_id": staff.wx_user_id,
                        }
                    )
                    continue
                member_payload.append(
                    {
                        "staff_name": getattr(staff, "name", None) or staff.wx_user_id,
                        "wx_user_id": staff.wx_user_id,
                        "items": [_item(e) for e in staff_entries],
                    }
                )
            if member_payload:
                groups_payload.append({"group_id": group.id, "group_name": group.name, "members": member_payload})
        payload: Dict[str, Any] = {
            "stats": {
                "impl_count": sum(1 for e in entries if e.minutes_type == MINUTES_TYPE_IMPLEMENTATION),
                "visit_count": sum(1 for e in entries if e.minutes_type != MINUTES_TYPE_IMPLEMENTATION),
                "member_count": len(entries_by_sender),
                "zero_submission_members": zero_submission,
            },
            "groups": groups_payload,
        }
        return payload, {e.msgid for e in entries}

    @staticmethod
    def _drop_minutes_messages(
        groups: List[Tuple[str, str, List[Dict[str, Any]]]], minutes_msgids: Set[str]
    ) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
        """
        从群消息中剔除纪要消息（LLM 维度输入专用：纪要不进其他 LLM 栏目）。

        :param groups: 群消息
        :param minutes_msgids: 纪要消息 msgid 集合
        :return: 剔除后的群消息
        :rtype: List[Tuple[str, str, List[Dict[str, Any]]]]
        """
        if not minutes_msgids:
            return groups
        return [
            (roomid, room_name, [m for m in msgs if m.get("msgid") not in minutes_msgids])
            for roomid, room_name, msgs in groups
        ]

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
        对每个群跑配对算法（排除收尾话术、按 slot 窗口过滤；任一我方侧回复即结束等待），拼装 ORM 事件。
        绑定群内首条回复来自非绑定员工（替回）的回合整体剔除，不落事件、不归因任何人（spec: timeout-any-staff-reply）。
        超时判定每轮现读控制中心配置（全局阈值 + 分人分档规则, 与超时提醒同源；enabled 不 gating 统计），
        事件落库时按当时生效档位固化 ``is_timeout`` 快照（spec: chat-reply-timeout-metric）。

        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :param bindings_map: roomid → 解析结果(绑定并集 + 负责模式)；用于替回剔除与负责模式打标，不过滤回复有效性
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

        # 每轮报告生成现读控制中心配置（与超时提醒同源同份, spec: chat-reply-timeout-metric）：
        # enabled 只控制提醒推送不 gating 日报统计；读库失败异常上抛（fail-loud, 不静默回退 env）
        config_service = SystemConfigService(self.db)
        timeout_config = await config_service.get_reply_timeout_config()
        timeout_rules, _whitelist = await config_service.get_timeout_rules()
        logger.info(
            "报告超时判定控制中心配置: date={} slot={} threshold_seconds={} timeout_rules={}",
            report_date,
            time_slot,
            timeout_config.threshold_seconds,
            len(timeout_rules),
        )
        events: List[ChatAnalysisReplyEvent] = []
        for roomid, room_name, msgs in groups:
            # 过滤掉被意图分类标记为 acknowledgment/noise 的客户消息
            filtered = [m for m in msgs if m["msgid"] not in exclude_msgids]
            # 绑定解析：用于替回剔除、负责模式打标与未回复归责；不再过滤回复有效性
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
            )
            msgid2sender = {m["msgid"]: m for m in msgs}
            for pe in pair_events:
                responder_staff = None
                responder_wx_user_id = None
                if pe.responder_type == 2 and pe.reply_msgid:
                    responder_wx_user_id = (msgid2sender.get(pe.reply_msgid) or {}).get("from_user")
                    responder_staff = staff_map.get(responder_wx_user_id) if responder_wx_user_id else None
                    # 替回剔除：绑定群内非绑定员工的替回回合整体不进统计（不产生时长/超时/未回复指标，
                    # 不归因替回人或绑定人）；未绑定群（bound_set=None）维持现状不剔除
                    if bound_set is not None and responder_wx_user_id not in bound_set:
                        continue
                customer = customer_map.get(pe.customer_wx_user_id)
                department_id = getattr(responder_staff, "department_id", None) if responder_staff else None
                # 落库快照口径（spec: chat-reply-timeout-metric）：按当时生效配置解析生效阈值 —
                # 已回复=实际回复人档位、未回复/异常未命中=绑定集合最小档、未绑定群=全局默认；
                # 锚定客户问题时间（北京时间）
                effective_threshold = resolve_report_threshold_seconds(
                    room_name,
                    sorted(bound_set) if bound_set else [],
                    timeout_rules,
                    datetime.fromtimestamp(pe.question_msgtime / 1000, tz=CST),
                    timeout_config.threshold_seconds,
                    responder_wx_user_id,
                )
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
                        is_timeout=TimeoutSpecification(effective_threshold).is_satisfied(pe.reply_duration_seconds),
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
        llm_context: Optional[DateLLMContext] = None,
    ) -> str:
        """
        处理某日某时段的跨群聊天分析报告。

        LLM 分析（意图分类 + 三维）默认由 ``process_date`` 在 date 级执行一次并经
        ``llm_context`` 传入复用（用量已在 date 级汇总，槽内不再重置累计器）；
        直调本方法（单槽手动重跑）且未传 context 时，退回槽内自行执行 LLM 的原行为。

        :param report_date: 报告日期
        :param time_slot: day / evening / night
        :param skip_llm: True 时跳过 LLM 分析
        :param max_llm_rooms: 仅对消息最多的前 N 个群跑 LLM 分析（仅槽内自跑路径生效）
        :param llm_context: date 级 LLM 分析上下文（process_date 传入）
        :return: succeeded / skipped / failed
        :rtype: str
        """
        started_at = monotonic()
        self._report_date = report_date
        self._time_slot = time_slot
        # date 级上下文复用时用量已在 date 级汇总打点，槽内不再重置累计器
        owns_usage_tracker = llm_context is None
        if owns_usage_tracker:
            self._usage_tracker = UsageTracker()
        logger.info("聊天分析报告时段开始 date={} slot={}", report_date, time_slot)
        slot_start_ms, slot_end_ms = self._slot_window_ms(report_date, time_slot)
        scan_start = datetime.fromtimestamp(slot_start_ms / 1000, tz=CST)
        scan_end = datetime.fromtimestamp(slot_end_ms / 1000, tz=CST)

        records = llm_context.records if llm_context is not None else await self._load_group_records(report_date)
        groups_raw, dropped_notice_msgs, dropped_burst_msgs = self._build_groups_raw(records)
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
                settings.CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD,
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

        last_error: Optional[str] = llm_context.last_error if llm_context is not None else None
        try:
            # 0. 意图分类（过滤收尾话术）——date 级复用 / 槽内自跑 / skip_llm 跳过
            exclude_msgids: Set[str] = self._deterministic_ending_msgids(groups_raw)
            if skip_llm and report is not None:
                # 口径翻新重跑（skip_llm）：复用存量 LLM 意图排除集，消息排除口径与原报告保持一致
                stored_intent = report.intent_classification_json or {}
                exclude_msgids |= set(stored_intent.get("excluded_msgids") or [])
            intent_summary: Dict[str, Any] = {
                "excluded_msgids": list(exclude_msgids),
                "excluded_count": len(exclude_msgids),
            }
            codec: Optional[_TranscriptCodec] = None
            if llm_context is not None:
                exclude_msgids = set(llm_context.exclude_msgids)
                intent_summary = dict(llm_context.intent_summary)
            elif not skip_llm:
                try:
                    codec = self._build_transcript_codec(groups_raw)
                    exclude_msgids |= await self._classify_message_intents(groups_raw, codec)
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

            # 0.2 实施纪要（day 槽承载当日全部条目；evening/night 不产出 payload）：
            # 纪要消息不作为配对有效回复（并入排除集）、不进其他 LLM 栏目输入（见 3）
            minutes_payload: Optional[Dict[str, Any]] = None
            if time_slot == "day":
                minutes_payload, _minutes_msgids = await self._compute_minutes(groups_raw, skip_llm=skip_llm)
            else:
                _light_entries, _ = await self._collect_minutes_entries(groups_raw)
                _minutes_msgids = {e.msgid for e in _light_entries}
            exclude_msgids |= _minutes_msgids

            # 1. 配对 → 事件落库（排除收尾话术 + slot 窗口 + 任一员工终点）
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

            # 3. 四维 LLM 分析（date 级复用 / 两批或合批 map_invoke；skip_llm 时跳过）
            requirement_result = RequirementAnalysisResult()
            demand_result = DemandAnalysisResult()
            service_result = ServiceQualityResult()
            product_result = ProductIssuesResult()
            if llm_context is not None:
                requirement_result = llm_context.requirement_result
                demand_result = llm_context.demand_result
                service_result = llm_context.service_result
                product_result = llm_context.product_result
            elif skip_llm:
                logger.info("已跳过 LLM 分析（skip_llm=True）slot={}", time_slot)
            else:
                # 纪要消息不进其他 LLM 栏目输入（口径保护）
                groups_for_llm = self._drop_minutes_messages(groups_raw, _minutes_msgids)
                if max_llm_rooms is not None:
                    groups_for_llm = sorted(groups_raw, key=lambda g: len(g[2]), reverse=True)[:max_llm_rooms]
                    logger.info(
                        "LLM 分析限定为消息最多的 {} 个群（共 {} 群）",
                        len(groups_for_llm),
                        len(groups_raw),
                    )
                try:
                    if codec is None:
                        codec = self._build_transcript_codec(groups_for_llm)
                    (
                        requirement_result,
                        demand_result,
                        service_result,
                        product_result,
                    ) = await self._analyze_dimensions(groups_for_llm, codec)
                except Exception as exc:
                    last_error = last_error or type(exc).__name__[:200]
                    logger.opt(exception=True).warning(
                        "维度批量分析失败: error_type={} error={}",
                        type(exc).__name__,
                        str(exc),
                    )

            # 4. KPI / 员工时效 / 客户咨询量（员工时效改为事件投影 + 归责策略双轨聚合）
            overview = await self.repository.aggregate_overview(report_date, time_slot)
            customer_volume = await self.repository.aggregate_customer_volume(report_date, time_slot, DEFAULT_TOP_N)
            # 本时段配对事件的回复消息集合：跨窗边界回复也计入发送消息量（口径与配对对齐）
            reply_msgids = {e.reply_msgid for e in events if e.reply_msgid}
            message_count_by_wx = self._compute_staff_message_counts(
                groups_raw, slot_start_ms, slot_end_ms, extra_reply_msgids=reply_msgids
            )
            bound_message_count_by_wx = self._compute_bound_staff_message_counts(
                groups_raw, bindings_map, slot_start_ms, slot_end_ms, extra_reply_msgids=reply_msgids
            )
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
                    report_date=e.report_date,
                )
                for e in slot_events
            ]
            # 员工时效双轨用绑定群口径（配对事件）；群回复统计为纯消息口径（发送即计入，不受绑定过滤）
            staff_snapshot = await self._aggregate_staff_timeliness(
                attribution_events, bound_message_count_by_wx, message_count_by_wx
            )
            group_reply_stats = await self._aggregate_group_reply_stats(groups_raw, message_count_by_wx)
            # 绑定覆盖率治理：报告期有消息但无任何有效绑定的群（绑定口径外缺口，推动补绑；不阻断生成）
            unbound_rooms = [
                {"roomid": roomid, "room_name": room_name or "", "message_count": len(messages)}
                for roomid, room_name, messages in groups_raw
                if roomid not in bindings_map
            ]
            unbound_rooms.sort(key=lambda item: item["message_count"], reverse=True)

            # 5. 写回各 JSON 字段
            report.overview_json = overview
            report.staff_snapshot_json = staff_snapshot
            report.group_reply_stats_json = group_reply_stats
            report.customer_volume_json = {"items": customer_volume}
            report.unbound_rooms_json = {"items": unbound_rooms}
            report.behavior_analysis_json = behavior
            report.intent_classification_json = intent_summary
            # skip_llm 翻新重跑：minutes_json 含 LLM 点评，与 LLM 栏目同语义保留既有值（无值才落新）
            if not skip_llm or not report.minutes_json:
                report.minutes_json = minutes_payload
            if not skip_llm:
                # skip_llm 翻新重跑（仅刷新配对/KPI/时效）时保留既有 LLM 栏目，不清空
                report.requirement_analysis_json = self._build_requirement_payload(requirement_result)
                report.demand_analysis_json = {
                    "topics": [t.model_dump() for t in demand_result.topics],
                    "demands": [d.model_dump() for d in demand_result.demands],
                    "top_questions": [q.model_dump() for q in demand_result.top_questions],
                }
                report.product_issues_json = {"items": [p.model_dump() for p in product_result.items]}
                report.service_quality_json = {
                    "resolution_rate": service_result.resolution_rate,
                    "closed_loop_count": service_result.closed_loop_count,
                    "unresolved_count": service_result.unresolved_count,
                    "issues": [i.model_dump() for i in service_result.issues],
                    "script_shortcomings": service_result.script_shortcomings,
                }
            report.model_name = (
                llm_context.model_name if llm_context is not None else getattr(get_llm(), "model_name", None)
            )
            report.status = "succeeded"
            report.generated_at = datetime.now(timezone.utc)
            report.last_error = last_error
            await self.db.commit()
            # 报告重生成成功 → 使旧分享 token/文件即时失效（局部 import 规避与 share service 的循环依赖；
            # 分享功能依赖缺失/失效异常均不阻断报告生成主流程）
            try:
                from app.services.chat_report_share_service import ChatReportShareService

                await ChatReportShareService(self.db).invalidate(report_date.isoformat(), time_slot)
            except Exception as share_exc:  # noqa: BLE001
                logger.warning(
                    "报告分享失效处理跳过: date={} slot={} error_type={} error={}",
                    report_date,
                    time_slot,
                    type(share_exc).__name__,
                    str(share_exc),
                )
            # 槽内自跑（单槽手动重跑）时打槽级汇总；date 级复用时已在 _prepare_date_llm_context 打点
            if owns_usage_tracker:
                logger.info(
                    "聊天分析报告 LLM 用量汇总 date={} slot={} calls={} input_tokens={} output_tokens={} "
                    "total_tokens={} wasted_calls={} wasted_output_tokens={}",
                    report_date,
                    time_slot,
                    self._usage_tracker.calls,
                    self._usage_tracker.input_tokens,
                    self._usage_tracker.output_tokens,
                    self._usage_tracker.total_tokens,
                    self._usage_tracker.wasted_calls,
                    self._usage_tracker.wasted_output_tokens,
                )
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
        time_slots: Optional[List[str]] = None,
        clear_existing: bool = False,
    ) -> Dict[str, str]:
        """
        处理某日的全部时段报告（编排层）。

        LLM 分析按 date 级执行一次（``_prepare_date_llm_context``：意图分类 + 三维分析，
        对全天消息只算一遍），随后循环各时段（默认 day + evening + night 三槽）做
        配对/KPI/行为聚合与落库，三槽复用同一份 LLM 结果与意图排除集。

        :param report_date: 报告日期
        :param skip_llm: True 时跳过 LLM 分析
        :param max_llm_rooms: 仅对消息最多的前 N 个群跑 LLM 分析
        :param time_slots: 指定时段子集，默认 day + evening + night 全部三槽
        :param clear_existing: True 时先硬删除该日全部时段的报告+事件，强制重生成（跳过幂等）
        :return: {time_slot: outcome}
        :rtype: Dict[str, str]
        """
        if clear_existing:
            cleared = await self.repository.clear_by_date(report_date)
            await self.db.commit()
            logger.info("已清空 {} 旧报告 {} 份（含事件），即将重生成", report_date, cleared)
        slots = time_slots or list(TIME_SLOTS.keys())
        llm_context: Optional[DateLLMContext] = None
        if not skip_llm:
            llm_context = await self._prepare_date_llm_context(report_date, slots, max_llm_rooms)
        results: Dict[str, str] = {}
        for slot in slots:
            results[slot] = await self.process_slot(
                report_date,
                slot,
                skip_llm=skip_llm,
                max_llm_rooms=max_llm_rooms,
                llm_context=llm_context,
            )
        return results

    async def _prepare_date_llm_context(
        self, report_date: date, slots: List[str], max_llm_rooms: Optional[int] = None
    ) -> Optional[DateLLMContext]:
        """
        date 级 LLM 分析（意图分类 + 三维），一次计算、三槽复用。

        全部目标时段均满足幂等跳过条件（已 succeeded 且源数据指纹一致，或同指纹重试
        耗尽）时返回 None——各槽自行 skipped，不产生任何 LLM 费用。LLM 阶段异常
        不上抛：产出空结果 + last_error 记录异常类型，槽位报告仍可生成（降级语义）。

        :param report_date: 报告日期
        :param slots: 目标时段列表
        :param max_llm_rooms: 仅对消息最多的前 N 个群跑 LLM 分析
        :return: date 级 LLM 上下文；无需 LLM 时 None
        :rtype: Optional[DateLLMContext]
        """
        started_at = monotonic()
        records = await self._load_group_records(report_date)
        groups_raw, _dropped_notices, _dropped_bursts = self._build_groups_raw(records)
        fingerprint = self.source_fingerprint([(roomid, msgs) for roomid, _, msgs in groups_raw])
        # 幂等预检（与 process_slot 的跳过条件一致）：全部槽位可跳过则不产生 LLM 费用
        pending_slots: List[str] = []
        for slot in slots:
            existing = await self.repository.get_by_date_and_slot(report_date, slot)
            skippable = (
                existing is not None
                and existing.source_fingerprint == fingerprint
                and (existing.status == "succeeded" or existing.retry_count >= MAX_RETRY_COUNT)
            )
            if not skippable:
                pending_slots.append(slot)
        if not pending_slots:
            logger.info(
                "date 级 LLM 分析跳过（全部时段源数据指纹一致且已完成）: date={} rooms={}",
                report_date,
                len(groups_raw),
            )
            return None

        self._report_date = report_date
        self._time_slot = None
        self._usage_tracker = UsageTracker()
        # 纪要消息不进其他 LLM 栏目输入（口径保护）；指纹仍按原始 groups 计算，不受过滤影响
        _minutes_entries, _ = await self._collect_minutes_entries(groups_raw)
        groups_llm_input = self._drop_minutes_messages(groups_raw, {e.msgid for e in _minutes_entries})
        codec = self._build_transcript_codec(groups_llm_input)
        last_error: Optional[str] = None
        exclude_msgids: Set[str] = self._deterministic_ending_msgids(groups_raw)
        intent_summary: Dict[str, Any] = {
            "excluded_msgids": list(exclude_msgids),
            "excluded_count": len(exclude_msgids),
        }
        try:
            exclude_msgids |= await self._classify_message_intents(groups_raw, codec)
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
        requirement_result = RequirementAnalysisResult()
        demand_result = DemandAnalysisResult()
        service_result = ServiceQualityResult()
        product_result = ProductIssuesResult()
        try:
            groups_for_llm = groups_llm_input
            if max_llm_rooms is not None:
                groups_for_llm = sorted(groups_llm_input, key=lambda g: len(g[2]), reverse=True)[:max_llm_rooms]
                logger.info(
                    "LLM 分析限定为消息最多的 {} 个群（共 {} 群）",
                    len(groups_for_llm),
                    len(groups_raw),
                )
            (
                requirement_result,
                demand_result,
                service_result,
                product_result,
            ) = await self._analyze_dimensions(groups_for_llm, codec)
        except Exception as exc:
            last_error = last_error or type(exc).__name__[:200]
            logger.opt(exception=True).warning(
                "维度批量分析失败: error_type={} error={}",
                type(exc).__name__,
                str(exc),
            )
        model_name = getattr(get_llm(), "model_name", None)
        logger.info(
            "聊天分析报告 LLM 用量汇总 date={} slot=all calls={} input_tokens={} output_tokens={} "
            "total_tokens={} wasted_calls={} wasted_output_tokens={} elapsed_seconds={:.3f}",
            report_date,
            self._usage_tracker.calls,
            self._usage_tracker.input_tokens,
            self._usage_tracker.output_tokens,
            self._usage_tracker.total_tokens,
            self._usage_tracker.wasted_calls,
            self._usage_tracker.wasted_output_tokens,
            monotonic() - started_at,
        )
        return DateLLMContext(
            records=records,
            exclude_msgids=exclude_msgids,
            intent_summary=intent_summary,
            requirement_result=requirement_result,
            demand_result=demand_result,
            service_result=service_result,
            product_result=product_result,
            model_name=model_name,
            last_error=last_error,
        )

    async def _map_department_names(self, department_ids: List[int]) -> Dict[int, str]:
        """批量查询部门 id → 名称映射（走 DepartmentRepository）。"""
        return await DepartmentRepository(self.db).map_names_by_ids(department_ids)

    @staticmethod
    def _compute_staff_message_counts(
        groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        slot_start_ms: int,
        slot_end_ms: int,
        extra_reply_msgids: Optional[Set[str]] = None,
    ) -> Dict[str, int]:
        """
        统计当前时段窗口内每个 wx_user_id 发出的 sender_type=2 消息数（全群口径）。

        全群口径仅用于「员工群回复统计」与「未匹配回复人」；员工时效双轨请用
        ``_compute_bound_staff_message_counts``（绑定群口径）。

        计数口径与配对对齐：除窗口内消息外，msgid 命中 ``extra_reply_msgids``（本时段配对事件
        的回复消息集合）的消息也计入 —— 覆盖「问题在窗口内、回复跨出窗口」的边界跨接场景，
        保证同一报告内"回复量(群) ≥ 1 ⟹ 发送消息量 ≥ 1"。

        :param groups: 多群消息列表
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :param extra_reply_msgids: 本时段配对事件的回复消息 msgid 集合（跨窗边界回复补计用）
        :type extra_reply_msgids: Optional[Set[str]]
        :return: wx_user_id → 时段内消息数
        :rtype: Dict[str, int]
        """
        counts: Counter = Counter()
        for _roomid, _room_name, msgs in groups:
            for m in msgs:
                if int(m.get("sender_type") or 0) != 2:
                    continue
                msgtime = int(m.get("msgtime") or 0)
                in_window = slot_start_ms <= msgtime < slot_end_ms
                if not in_window and (extra_reply_msgids is None or m["msgid"] not in extra_reply_msgids):
                    continue
                uid = str(m.get("from_user") or "")
                if uid:
                    counts[uid] += 1
        return dict(counts)

    @staticmethod
    def _compute_bound_staff_message_counts(
        groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        bindings_map: Optional[Dict[str, ResponderResolution]],
        slot_start_ms: int,
        slot_end_ms: int,
        extra_reply_msgids: Optional[Set[str]] = None,
    ) -> Dict[str, int]:
        """
        绑定群口径的发送消息量：仅统计员工在其绑定群（resolution 有效回复人集合包含该员工）内
        发出的 sender_type=2 消息；未绑定群、非绑定成员的消息均不计入。

        计数口径与配对对齐：除窗口内消息外，msgid 命中 ``extra_reply_msgids``（本时段配对事件
        的回复消息集合）的消息也计入 —— 跨窗边界回复事件本就经过绑定过滤，天然满足绑定口径。

        :param groups: 多群消息列表
        :type groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :param bindings_map: roomid → 解析结果（有效回复人集合 + 负责模式）
        :type bindings_map: Optional[Dict[str, ResponderResolution]]
        :param slot_start_ms: 时段下界（毫秒）
        :param slot_end_ms: 时段上界（毫秒）
        :param extra_reply_msgids: 本时段配对事件的回复消息 msgid 集合（跨窗边界回复补计用）
        :type extra_reply_msgids: Optional[Set[str]]
        :return: wx_user_id → 时段内绑定群消息数
        :rtype: Dict[str, int]
        """
        counts: Counter = Counter()
        for roomid, _room_name, msgs in groups:
            resolution = bindings_map.get(roomid) if bindings_map else None
            if resolution is None:
                continue
            bound_set = resolution.responder_wx_user_ids
            for m in msgs:
                if int(m.get("sender_type") or 0) != 2:
                    continue
                msgtime = int(m.get("msgtime") or 0)
                in_window = slot_start_ms <= msgtime < slot_end_ms
                if not in_window and (extra_reply_msgids is None or m["msgid"] not in extra_reply_msgids):
                    continue
                uid = str(m.get("from_user") or "")
                if uid and uid in bound_set:
                    counts[uid] += 1
        return dict(counts)

    async def _aggregate_staff_timeliness(
        self,
        events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
        unmatched_message_count_by_wx: Optional[Dict[Optional[str], int]] = None,
        distinct_by_day: bool = False,
    ) -> Dict[str, Any]:
        """
        按负责模式双轨聚合员工时效（独占 / 共享 + 未匹配回复人）。

        :param events: 时段全部事件（归责投影）
        :type events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内绑定群发送消息量（独占/共享轨道口径）
        :type message_count_by_wx: Dict[Optional[str], int]
        :param unmatched_message_count_by_wx: 未匹配回复人的全群口径消息量（未绑定群无绑定概念）；
            None 时回退使用 message_count_by_wx
        :type unmatched_message_count_by_wx: Optional[Dict[Optional[str], int]]
        :param distinct_by_day: True 时各轨回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)，
            每个自然日每个群记 1、整月累加；False（默认，日报）去重键为群id，同一群只计 1
        :type distinct_by_day: bool
        :return: {exclusive, shared, unmatched_responders}
        :rtype: Dict[str, Any]
        """
        exclusive_events = [e for e in events if e.responsibility_mode == MODE_EXCLUSIVE]
        shared_events = [e for e in events if e.responsibility_mode == MODE_SHARED]
        none_events = [e for e in events if e.responsibility_mode is None]
        dept_ids = {e.department_id for e in events if e.department_id is not None}
        dept_name_map = await self._map_department_names(list(dept_ids))
        exclusive_track = AttributionStrategyFactory.resolve(MODE_EXCLUSIVE).aggregate(
            exclusive_events, message_count_by_wx, dept_name_map, distinct_by_day
        )
        shared_track = AttributionStrategyFactory.resolve(MODE_SHARED).aggregate(
            shared_events, message_count_by_wx, dept_name_map, distinct_by_day
        )
        unmatched_responders = self._aggregate_unmatched(
            none_events,
            unmatched_message_count_by_wx if unmatched_message_count_by_wx is not None else message_count_by_wx,
            distinct_by_day,
        )
        return {
            "exclusive": exclusive_track,
            "shared": shared_track,
            "unmatched_responders": unmatched_responders,
        }

    async def _map_active_staff_by_wx(self, wx_user_ids: List[str]) -> Dict[str, Any]:
        """
        企微 userid → 在职员工映射（群回复统计的员工主数据匹配，独立方法便于测试打桩）。

        :param wx_user_ids: 企微 userid 列表
        :type wx_user_ids: List[str]
        :return: wx_user_id → 员工 ORM（含 name / department_id）
        :rtype: Dict[str, Any]
        """
        return await StaffRepository(self.db).map_active_by_wx_user_ids(wx_user_ids)

    async def _aggregate_group_reply_stats(
        self,
        messages_groups: List[Tuple[str, str, List[Dict[str, Any]]]],
        message_count_by_wx: Dict[Optional[str], int],
        distinct_by_day: bool = False,
    ) -> Dict[str, Any]:
        """
        全群口径员工群回复统计（纯消息口径，不依赖配对事件、不受绑定过滤）：回复量(群)=该员工
        发送过消息的去重群数（发送即计入，无需客户提问配对），发送消息总数=时段内消息量。

        与员工时效分析的区别：时效双轨走配对事件（绑定考核口径，非绑定员工回复被过滤）；
        本统计直接扫过滤后群消息（sender_type=2），任何员工的发送都计入，衡量发言活跃度。
        员工名三级兜底：在职员工主数据 name → 消息 from_user_name → "-"。
        部门维度：department_id 取生成时刻在职员工主数据所属部门，department_name 为生成时刻部门名称
        快照；未匹配员工主数据者两字段为空（渲染端归入"未分配部门"）。

        :param messages_groups: 多群过滤后消息列表（与消息量计数同一份口径）
        :type messages_groups: List[Tuple[str, str, List[Dict[str, Any]]]]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为
            (消息时间上海时区日期, 群id)，每个自然日每个群记 1、整月累加；
            False（默认，日报）去重键为群id，同一群只计 1
        :type distinct_by_day: bool
        :return: {"items": [...]}，按回复量(群)降序（同量按企微id字典序），单项含 department_id/department_name
        :rtype: Dict[str, Any]
        """
        wx_name_map: Dict[str, str] = {}
        by_wx: Dict[str, Dict[str, Any]] = {}
        for roomid, _room_name, msgs in messages_groups:
            for m in msgs:
                if int(m.get("sender_type") or 0) != 2:
                    continue
                uid = str(m.get("from_user") or "")
                if not uid:
                    continue
                name = str(m.get("from_user_name") or "").strip()
                if name and uid not in wx_name_map:
                    wx_name_map[uid] = name
                entry = by_wx.setdefault(uid, {"replied_rooms": set()})
                if distinct_by_day:
                    day = datetime.fromtimestamp(int(m.get("msgtime") or 0) / 1000, tz=CST).date()
                    entry["replied_rooms"].add((day, roomid))
                else:
                    entry["replied_rooms"].add(roomid)

        staff_map = await self._map_active_staff_by_wx(list(by_wx.keys()))
        dept_ids = {
            getattr(staff, "department_id", None)
            for staff in staff_map.values()
            if getattr(staff, "department_id", None) is not None
        }
        dept_name_map = await self._map_department_names(sorted(dept_ids))

        items = [
            {
                "responder_wx_user_id": wx,
                "staff_name": getattr(staff_map.get(wx), "name", None) or wx_name_map.get(wx) or "-",
                "department_id": getattr(staff_map.get(wx), "department_id", None),
                "department_name": (
                    dept_name_map.get(getattr(staff_map.get(wx), "department_id", None), "")
                    if getattr(staff_map.get(wx), "department_id", None) is not None
                    else ""
                ),
                "replied_room_count": len(entry["replied_rooms"]),
                "message_count": message_count_by_wx.get(wx, 0),
            }
            for wx, entry in by_wx.items()
        ]
        items.sort(key=lambda item: (-item["replied_room_count"], item["responder_wx_user_id"]))
        return {"items": items}

    @staticmethod
    def _aggregate_unmatched(
        none_events: List[AttributionEvent],
        message_count_by_wx: Dict[Optional[str], int],
        distinct_by_day: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        未绑定群（mode=None）的人工回复按回复人聚合（去重群数 + 回合数 + 发送消息量）。

        注意：此处仅收 staff_id 为 None 的未匹配回复人；未绑定群中已匹配员工的回复不进入任何轨道
        （设计意图：仅绑定组覆盖的群参与员工时效考核），如需考核请先完成绑定。

        :param none_events: 未绑定模式全部事件
        :type none_events: List[AttributionEvent]
        :param message_count_by_wx: wx_user_id → 时段内发送消息量
        :type message_count_by_wx: Dict[Optional[str], int]
        :param distinct_by_day: True 时回复量采用群·日口径（月报）：去重键为 (报告日期, 群id)；
            False（默认，日报）去重键为群id
        :type distinct_by_day: bool
        :return: 未匹配回复人统计列表
        :rtype: List[Dict[str, Any]]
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
            entry["replied_rooms"].add((e.report_date, e.roomid) if distinct_by_day else e.roomid)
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
