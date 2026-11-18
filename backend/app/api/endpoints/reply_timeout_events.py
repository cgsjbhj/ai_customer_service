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

from app.api.deps import get_current_user, get_db
from app.models.reply_timeout_event import ReplyTimeoutEvent
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.services.system_config_service import SystemConfigService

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


class FilterWordRequest(BaseModel):
    """过滤词条请求。"""

    word: str = Field(default="", description="词条（超时事件首条客户消息内容）")


@router.post("/reply-timeout/filter-word/list")
async def list_filter_words(db: AsyncSession = Depends(get_db)) -> ApiResponse[dict]:
    """过滤词库全量查询（预置词库 + 自定义词条, spec: timeout-filter-pool）。"""
    data = await SystemConfigService(db).list_filter_words()
    return success(data)


@router.post("/reply-timeout/filter-word/add")
async def add_filter_word(
    req: FilterWordRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """勾选入池：词条以完全匹配模式进入过滤词库（幂等, 非文本占位拒绝）。"""
    data = await SystemConfigService(db).append_filter_word(req.word, updated_by=user.username)
    await db.commit()  # get_db 不自动提交, 漏 commit 时 upsert 仅 flush 会在请求结束回滚（2026-11-17 生产入池丢失）
    return success(data)


@router.post("/reply-timeout/filter-word/remove")
async def remove_filter_word(
    req: FilterWordRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[dict]:
    """删除自定义过滤词条（预置词库只读）。"""
    data = await SystemConfigService(db).remove_filter_word(req.word, updated_by=user.username)
    await db.commit()  # 同 add：upsert 仅 flush, 需显式提交（否则删词同样不落库）
    return success(data)
