#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_record.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 群聊记录查询端点 (只读 GET 接口)

from datetime import date, datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.chat_record import ChatRecordDay
from app.models.user import User
from app.repositories.chat_record import ChatRecordRepository
from app.schemas.chat_record import (
    ALLOWED_PAGE_SIZES,
    ChatMessageItem,
    ChatRecordExportRequest,
    ChatRecordExportResponse,
    ChatRecordGroupItem,
    ListMessagesResponse,
)
from app.schemas.common import ApiResponse, success
from app.services.chat_record_export import export_chat_records

router = APIRouter(tags=["chat-records"])


def _format_msgtime(ts: int) -> str:
    """将 Unix 秒级时间戳转为 yyyy-mm-dd hh:mm:ss (东八区)"""
    if not ts:
        return ""
    dt = datetime.fromtimestamp(ts / 1000, tz=timezone(timedelta(hours=8)))
    return dt.strftime("%Y-%m-%d %H:%M:%S")


@router.get("/chat-records/groups")
async def list_groups(
    collect_date: str = Query(default="", description="日期 (ISO, 如 2026-07-12), 空则默认前一天"),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=20, description="每页条数 (10/20/50/100)"),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """
    获取群聊列表（分页），可选按日期过滤

    :param collect_date: ISO 日期字符串, 为空默认前一天
    :param page: 页码，从 1 开始
    :param page_size: 每页条数 (10/20/50/100)
    :param db: DB session
    :param _current_user: 当前用户
    :return: 分页群聊摘要列表
    """
    if page_size not in ALLOWED_PAGE_SIZES:
        raise HTTPException(status_code=422, detail=f"page_size 必须是 {ALLOWED_PAGE_SIZES} 之一")

    if not collect_date:
        collect_date = (date.today() - timedelta(days=1)).isoformat()

    repo = ChatRecordRepository(db)
    records, total = await repo.list_groups(
        collect_date=collect_date,
        page=page,
        page_size=page_size,
    )

    items = [
        ChatRecordGroupItem(
            roomid=r.roomid,
            room_name=r.room_name,
            message_count=r.message_count,
            collect_date=(r.collect_date.isoformat() if hasattr(r.collect_date, "isoformat") else str(r.collect_date)),
        )
        for r in records
    ]

    return success(
        data={
            "items": items,
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    )


@router.get("/chat-records/messages")
async def list_messages(
    collect_date: str = Query(..., description="日期 (ISO, 如 2026-07-12)"),
    roomid: str = Query(..., description="企微群聊 ID"),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=0, description="每页条数，0 表示返回全部"),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ApiResponse[ListMessagesResponse]:
    """
    获取某天某个群的分页消息

    :param collect_date: ISO 日期字符串
    :param roomid: 企微群聊 ID
    :param page: 页码，从 1 开始
    :param page_size: 每页条数，0 表示返回全部消息，否则为 10/20/50/100
    :param db: DB session
    :param _current_user: 当前用户
    :return: 分页消息列表
    """
    if page_size != 0 and page_size not in ALLOWED_PAGE_SIZES:
        raise HTTPException(
            status_code=422,
            detail=f"page_size 必须是 {ALLOWED_PAGE_SIZES} 之一，或 0 表示全部",
        )

    repo = ChatRecordRepository(db)
    record = await repo.get_by_date_and_room(collect_date, roomid)

    if record is None:
        return success(
            data=ListMessagesResponse(
                roomid=roomid,
                room_name=None,
                collect_date=collect_date,
                message_count=0,
                messages=[],
                page=page,
                page_size=page_size,
            )
        )

    all_messages = [
        ChatMessageItem(
            msgid=m.get("msgid", ""),
            from_user=m.get("from_user", ""),
            from_user_name=m.get("from_user_name"),
            msgtype=m.get("msgtype", ""),
            content=m.get("content"),
            sdkfileid=m.get("sdkfileid"),
            msgtime=_format_msgtime(m.get("msgtime", 0)),
            sender_type=m.get("sender_type", 0),
            image_url=m.get("image_url"),
            file_record_id=m.get("file_record_id"),
        )
        for m in (record.messages_json or [])
    ]

    # 分页切片（page_size=0 时返回全部）
    if page_size > 0:
        start = (page - 1) * page_size
        end = start + page_size
        messages = all_messages[start:end]
    else:
        messages = all_messages

    return success(
        data=ListMessagesResponse(
            roomid=record.roomid,
            room_name=record.room_name,
            collect_date=(
                record.collect_date.isoformat()
                if hasattr(record.collect_date, "isoformat")
                else str(record.collect_date)
            ),
            message_count=record.message_count,
            messages=messages,
            page=page,
            page_size=page_size,
        )
    )


@router.get("/chat-records/dates")
async def list_available_dates(
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ApiResponse[List[str]]:
    """
    获取有数据的日期列表（用于前端日期选择器）

    :param db: DB session
    :param _current_user: 当前用户
    :return: ISO 日期字符串列表
    """
    stmt = select(ChatRecordDay.collect_date).distinct().order_by(ChatRecordDay.collect_date.desc())
    result = await db.execute(stmt)
    dates = [row[0].isoformat() for row in result.all()]

    return success(data=dates)


@router.post("/chat-records/export")
async def export_chat_records_endpoint(
    req: ChatRecordExportRequest,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ApiResponse[ChatRecordExportResponse]:
    """
    群聊记录 Excel 导出（当日全部群全部消息，xlsx 字节 base64 走统一响应）

    collect_date 为空串时默认前一天（与群聊列表接口语义一致）。
    导出全量不分页、不限定单个群，顺序按群 ID 升序、群内按消息原序平铺。

    :param req: 导出请求
    :param db: DB session
    :param _current_user: 当前用户
    :return: 统一 {code,msg,data:{filename,content_base64}} 响应
    """
    filename, content_base64 = await export_chat_records(db, req.collect_date)
    return success(data=ChatRecordExportResponse(filename=filename, content_base64=content_base64))
