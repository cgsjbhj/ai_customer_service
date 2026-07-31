#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要查询端点

from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.chat_record import ChatRecordDay
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.group_daily_chat_summary import GroupDailyChatSummaryRepository
from app.schemas.chat_record import ALLOWED_PAGE_SIZES
from app.schemas.common import ApiResponse, success
from app.schemas.group_daily_chat_summary import (
    EvidenceItem,
    GroupDailyChatSummaryContent,
    ListSummariesRequest,
    SummaryDetailRequest,
    SummaryDetailResponse,
    SummaryListItem,
    SummaryListResponse,
)

router = APIRouter(tags=["chat-summaries"])


def _format_msgtime(ts: int) -> str:
    """
    将毫秒时间戳格式化为上海时区时间。
    :param ts: 毫秒时间戳
    :type ts: int
    :return: 格式化时间
    :rtype: str
    """
    if not ts:
        return ""
    return datetime.fromtimestamp(ts / 1000, tz=timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def _highest_risk_level(summary: Dict[str, object]) -> Optional[str]:
    """计算摘要风险的最高等级。"""
    levels = {"low": 1, "medium": 2, "high": 3}
    values = [item.get("level") for item in summary.get("risks", []) if isinstance(item, dict)]
    return max(values, key=lambda value: levels.get(value, 0), default=None)


@router.post("/chat-summaries/dates")
async def list_summary_dates(
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[List[str]]:
    """返回至少有成功摘要的可选日期。"""
    dates = await GroupDailyChatSummaryRepository(db).list_success_dates()
    return success(data=[item.isoformat() for item in dates])


@router.post("/chat-summaries/list")
async def list_summaries(
    request: ListSummariesRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[SummaryListResponse]:
    """按日期分页返回成功摘要。"""
    if request.page_size not in ALLOWED_PAGE_SIZES:
        raise AppException(
            ErrorCode.INVALID_REQUEST,
            f"page_size 必须是 {ALLOWED_PAGE_SIZES} 之一",
            422,
        )
    target_date = date.fromisoformat(request.collect_date) if request.collect_date else date.today() - timedelta(days=1)
    records, total = await GroupDailyChatSummaryRepository(db).list_success_by_date(
        target_date, request.page, request.page_size
    )
    items = []
    for record in records:
        summary = record.summary_json or {}
        items.append(
            SummaryListItem(
                collect_date=record.collect_date.isoformat(),
                roomid=record.roomid,
                room_name=record.room_name,
                source_message_count=record.source_message_count,
                overview=str(summary.get("overview", "")),
                status=record.status,
                highest_risk_level=_highest_risk_level(summary),
                generated_at=record.generated_at,
            )
        )
    return success(data=SummaryListResponse(items=items, page=request.page, page_size=request.page_size, total=total))


@router.post("/chat-summaries/detail")
async def summary_detail(
    request: SummaryDetailRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[SummaryDetailResponse]:
    """返回指定群日摘要及真实源消息证据。"""
    target_date = date.fromisoformat(request.collect_date)
    summary = await GroupDailyChatSummaryRepository(db).get_by_date_and_room(target_date, request.roomid)
    if summary is None or summary.status != "succeeded" or not summary.summary_json:
        raise AppException(ErrorCode.NOT_FOUND, "摘要不存在或尚未生成", 404)
    content = GroupDailyChatSummaryContent.model_validate(summary.summary_json)
    evidence_ids = {
        message_id
        for items in (
            content.customer_issues,
            content.service_actions,
            content.follow_ups,
            content.risks,
        )
        for item in items
        for message_id in item.evidence_message_ids
    }
    source = await ChatRecordRepository(db).get_by_date_and_room(request.collect_date, request.roomid)
    messages = {str(item.get("msgid")): item for item in (source.messages_json if source else [])}
    evidence = [
        EvidenceItem(
            msgid=message_id,
            from_user=str(messages[message_id].get("from_user", "")),
            from_user_name=messages[message_id].get("from_user_name"),
            msgtype=str(messages[message_id].get("msgtype", "")),
            content=messages[message_id].get("content"),
            msgtime=_format_msgtime(messages[message_id].get("msgtime", 0)),
            sender_type=messages[message_id].get("sender_type", 0),
        )
        for message_id in evidence_ids
        if message_id in messages
    ]
    return success(
        data=SummaryDetailResponse(
            collect_date=summary.collect_date.isoformat(),
            roomid=summary.roomid,
            room_name=summary.room_name,
            source_message_count=summary.source_message_count,
            generated_at=summary.generated_at,
            summary=content,
            evidence=evidence,
        )
    )
