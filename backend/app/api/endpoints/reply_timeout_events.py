#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_events.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时记录端点 — 事件筛选分页查询（记录页 + 指标分析数据源, spec: reply-timeout-rules「超时事件记录」）

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.reply_timeout_event import ReplyTimeoutEvent
from app.schemas.common import ApiResponse, success

router = APIRouter(tags=["reply-timeout"])


class TimeoutEventItem(BaseModel):
    """超时事件条目。"""

    id: int
    roomid: str
    room_name: Optional[str] = None
    first_msgid: str
    first_at: int
    excerpt: Optional[str] = None
    staff_wx_id: str
    staff_name: Optional[str] = None
    rule_name: str
    threshold_seconds: int
    reminded_at: str
    status: str
    replied_at: Optional[str] = None


class TimeoutEventListRequest(BaseModel):
    """超时事件查询请求。"""

    keyword: Optional[str] = Field(default=None, description="群名/摘要模糊")
    staff_wx_id: Optional[str] = Field(default=None, description="负责人过滤")
    status: Optional[str] = Field(default=None, description="pending_reply/replied/空=全部")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class TimeoutEventListResponse(BaseModel):
    """超时事件查询响应。"""

    items: list
    page: int
    page_size: int
    total: int


@router.post("/reply-timeout/events")
async def list_events(
    req: TimeoutEventListRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutEventListResponse]:
    """超时事件分页查询（群名摘要模糊 / 负责人 / 状态筛选）。"""
    conditions = [ReplyTimeoutEvent.is_deleted == 0]
    if req.keyword:
        like = f"%{req.keyword}%"
        conditions.append((ReplyTimeoutEvent.room_name.ilike(like)) | (ReplyTimeoutEvent.excerpt.ilike(like)))
    if req.staff_wx_id:
        conditions.append(ReplyTimeoutEvent.staff_wx_id == req.staff_wx_id)
    if req.status:
        conditions.append(ReplyTimeoutEvent.status == req.status)
    total = (await db.execute(select(func.count()).select_from(ReplyTimeoutEvent).where(*conditions))).scalar() or 0
    rows = await db.execute(
        select(ReplyTimeoutEvent)
        .where(*conditions)
        .order_by(ReplyTimeoutEvent.reminded_at.desc())
        .offset((req.page - 1) * req.page_size)
        .limit(req.page_size)
    )
    items = []
    for e in rows.scalars().all():
        items.append(
            TimeoutEventItem(
                id=e.id,
                roomid=e.roomid,
                room_name=e.room_name,
                first_msgid=e.first_msgid,
                first_at=e.first_at,
                excerpt=e.excerpt,
                staff_wx_id=e.staff_wx_id,
                staff_name=e.staff_name,
                rule_name=e.rule_name,
                threshold_seconds=e.threshold_seconds,
                reminded_at=e.reminded_at.isoformat() if e.reminded_at else "",
                status=e.status,
                replied_at=e.replied_at.isoformat() if e.replied_at else None,
            ).model_dump()
        )
    return success(TimeoutEventListResponse(items=items, page=req.page, page_size=req.page_size, total=int(total)))
