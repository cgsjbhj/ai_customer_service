#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要生成服务

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.group_daily_chat_summary.prompts import (
    CONSOLIDATION_PROMPT,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
)
from app.agents.llm import get_llm
from app.models.chat_record import ChatRecordDay
from app.models.group_daily_chat_summary import GroupDailyChatSummary
from app.repositories.group_daily_chat_summary import GroupDailyChatSummaryRepository
from app.repositories.room import RoomRepository
from app.schemas.group_daily_chat_summary import GroupDailyChatSummaryContent
from app.services.message_filters import drop_notice_messages
from utils.logger_setup import logger

MAX_RETRY_COUNT = 3
MAX_TRANSCRIPT_CHARS = 24000


class GroupDailyChatSummaryService:
    """负责摘要幂等判断、LLM 编排、证据校验与状态流转。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = GroupDailyChatSummaryRepository(db)

    def normalize_messages(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        规范化并稳定排序源消息。
        :param messages: 原始消息数组
        :type messages: List[Dict[str, Any]]
        :return: 可用于指纹和提示词的消息数组
        :rtype: List[Dict[str, Any]]
        """
        normalized: List[Dict[str, Any]] = []
        for index, message in enumerate(messages):
            msgid = str(message.get("msgid") or "")
            content = message.get("content") or ("【图片】" if message.get("msgtype") == "image" else "")
            if not msgid or not content:
                continue
            normalized.append(
                {
                    "msgid": msgid,
                    "sender": message.get("from_user_name") or message.get("from_user") or "未知发送人",
                    "sender_type": message.get("sender_type", 0),
                    "msgtype": message.get("msgtype", ""),
                    "content": content,
                    "msgtime": message.get("msgtime", 0),
                    "index": index,
                }
            )
        return sorted(normalized, key=lambda item: (item["msgtime"], item["msgid"], item["index"]))

    def source_fingerprint(self, messages: List[Dict[str, Any]]) -> str:
        """
        基于规范化消息计算稳定 SHA-256 指纹。
        :param messages: 规范化消息
        :type messages: List[Dict[str, Any]]
        :return: 十六进制 SHA-256 指纹
        :rtype: str
        """
        payload = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _format_transcript(self, messages: List[Dict[str, Any]]) -> str:
        """把规范化消息渲染为携带证据 ID 的时间序列文本。"""
        return "\n".join(
            f"[{item['msgid']}] {item['msgtime']} {item['sender']}({item['sender_type']}): {item['content']}"
            for item in messages
        )

    def _chunks(self, messages: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
        """按消息边界分割超长会话。"""
        chunks: List[List[Dict[str, Any]]] = []
        current: List[Dict[str, Any]] = []
        size = 0
        for item in messages:
            item_size = len(self._format_transcript([item])) + 1
            if current and size + item_size > MAX_TRANSCRIPT_CHARS:
                chunks.append(current)
                current = []
                size = 0
            current.append(item)
            size += item_size
        if current:
            chunks.append(current)
        return chunks

    async def _invoke(self, prompt: str) -> GroupDailyChatSummaryContent:
        """
        调用模型并解析严格结构化输出。
        :param prompt: 用户提示词
        :type prompt: str
        :return: 已解析结构化摘要
        :rtype: GroupDailyChatSummaryContent
        """
        response = await get_llm().ainvoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
        content = (
            response.content if isinstance(response.content, str) else json.dumps(response.content, ensure_ascii=False)
        )
        return GroupDailyChatSummaryContent.model_validate_json(content)

    def _validate_evidence(
        self, summary: GroupDailyChatSummaryContent, valid_ids: set[str]
    ) -> GroupDailyChatSummaryContent:
        """移除没有真实证据的模型条目。"""

        def valid(ids: List[str]) -> List[str]:
            return list(dict.fromkeys(message_id for message_id in ids if message_id in valid_ids))

        for items in (
            summary.customer_issues,
            summary.service_actions,
            summary.follow_ups,
            summary.risks,
        ):
            items[:] = [item for item in items if self._set_valid_evidence(item, valid)]
        return summary

    def _set_valid_evidence(self, item: Any, validator: Any) -> bool:
        """回写条目的有效证据，并返回条目是否可以保留。"""
        item.evidence_message_ids = validator(item.evidence_message_ids)
        return bool(item.evidence_message_ids)

    async def _generate(self, messages: List[Dict[str, Any]]) -> GroupDailyChatSummaryContent:
        """根据 token/字符预算生成最终摘要。"""
        chunks = self._chunks(messages)
        if len(chunks) == 1:
            result = await self._invoke(self._format_transcript(chunks[0]))
            return self._validate_evidence(result, {item["msgid"] for item in messages})
        partials: List[Dict[str, Any]] = []
        for chunk in chunks:
            result = await self._invoke(self._format_transcript(chunk))
            result = self._validate_evidence(result, {item["msgid"] for item in chunk})
            partials.append(result.model_dump())
        result = await self._invoke(f"{CONSOLIDATION_PROMPT}\n{json.dumps(partials, ensure_ascii=False)}")
        return self._validate_evidence(result, {item["msgid"] for item in messages})

    async def process_record(self, record: ChatRecordDay) -> str:
        """
        幂等处理一个群日源记录。
        :param record: 源群日记录
        :type record: ChatRecordDay
        :return: succeeded、skipped 或 failed
        :rtype: str
        """
        # 过滤通知/广告标识消息（与聊天分析报告同口径），不进入摘要分析
        messages = drop_notice_messages(self.normalize_messages(record.messages_json or []))
        # 确保群已注册到 rooms（不存在则新增），避免未预登记群漏入报告口径
        await RoomRepository(self.db).ensure_registered(record.roomid, record.room_name)
        fingerprint = self.source_fingerprint(messages)
        summary = await self.repository.get_by_date_and_room(record.collect_date, record.roomid)
        if summary and summary.status == "succeeded" and summary.source_fingerprint == fingerprint:
            return "skipped"
        if summary and summary.status == "generating" and summary.source_fingerprint == fingerprint:
            return "skipped"
        if summary and summary.source_fingerprint == fingerprint and summary.retry_count >= MAX_RETRY_COUNT:
            return "skipped"
        if summary is None:
            summary = GroupDailyChatSummary(
                collect_date=record.collect_date,
                roomid=record.roomid,
                room_name=record.room_name,
                source_message_count=len(messages),
                source_fingerprint=fingerprint,
                status="generating",
                prompt_version=PROMPT_VERSION,
            )
            self.db.add(summary)
        else:
            if summary.source_fingerprint != fingerprint:
                summary.retry_count = 0
            summary.room_name = record.room_name
            summary.source_message_count = len(messages)
            summary.source_fingerprint = fingerprint
            summary.status = "generating"
            summary.last_error = None
        await self.db.commit()
        try:
            if not messages:
                result = GroupDailyChatSummaryContent()
            else:
                result = await self._generate(messages)
            summary.summary_json = result.model_dump()
            summary.status = "succeeded"
            summary.generated_at = datetime.now(timezone.utc)
            summary.model_name = getattr(get_llm(), "model_name", None)
            summary.last_error = None
            await self.db.commit()
            logger.info(
                "群日摘要生成成功: date=%s roomid=%s message_count=%s",
                record.collect_date,
                record.roomid,
                len(messages),
            )
            return "succeeded"
        except (ValidationError, ValueError, TypeError) as exc:
            summary.status = "failed"
            summary.retry_count += 1
            summary.last_error = "invalid_model_output"
            await self.db.commit()
            logger.warning(
                "群日摘要输出无效: date=%s roomid=%s error=%s",
                record.collect_date,
                record.roomid,
                type(exc).__name__,
            )
            return "failed"
        except Exception as exc:
            await self.db.rollback()
            summary = await self.repository.get_by_date_and_room(record.collect_date, record.roomid)
            if summary:
                summary.status = "failed"
                summary.retry_count += 1
                summary.last_error = type(exc).__name__[:200]
                await self.db.commit()
            logger.warning(
                "群日摘要生成失败: date=%s roomid=%s error=%s",
                record.collect_date,
                record.roomid,
                type(exc).__name__,
            )
            return "failed"

    async def process_dates(self, collect_dates: List[date], roomid: Optional[str] = None) -> Dict[str, int]:
        """批量处理已完成采集日期，并隔离单条失败。"""
        # 批量预同步群列表到 rooms（逐条 ensure_registered 的双保险）
        await RoomRepository(self.db).sync_from_chat_records()
        records = await self.repository.list_completed_records(collect_dates, roomid)
        result = {"scanned": len(records), "succeeded": 0, "skipped": 0, "failed": 0}
        for record in records:
            outcome = await self.process_record(record)
            result[outcome] += 1
        return result
