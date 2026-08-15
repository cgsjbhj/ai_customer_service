#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告查询端点（全部 POST，受 get_current_user 保护；按 report_date + time_slot 查询）

from datetime import date
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.repositories.chat_analysis_report import (
    ChatAnalysisReportRepository,
    DEFAULT_TOP_N,
)
from app.schemas.chat_analysis_report import (
    CustomerVolumeRequest,
    ModuleStatusRequest,
    ModuleStatusResponse,
    OverviewRequest,
    ReportDateRequest,
    StaffTimelinessRequest,
    StaffTimelinessResponse,
    TimeoutConversationExportRequest,
    TimeoutConversationExportResponse,
    TimeoutConversationItem,
    TimeoutConversationsRequest,
    TimeoutConversationsResponse,
)
from app.schemas.common import ApiResponse, success
from app.services.chat_analysis_export import export_timeout_conversations

router = APIRouter(tags=["chat-analysis"])

_EMPTY_EXCLUSIVE: Dict[str, Any] = {"coverage": {}, "departments": [], "unassigned_department_staffs": []}
_EMPTY_SHARED: Dict[str, Any] = {"coverage": {}, "team": {}, "individual_contrib": []}


def _require_succeeded(report: Optional[Any], target_date: date, time_slot: str) -> Any:
    """校验报告存在且 succeeded，否则抛 404。"""
    if report is None or report.status != "succeeded":
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message=f"{target_date.isoformat()} {time_slot} 报告尚未生成",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return report


@router.post("/chat-analysis/dates")
async def list_report_dates(
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[list[Dict[str, str]]]:
    """返回含成功报告的 (日期, 时段) 列表（倒序）。"""
    pairs = await ChatAnalysisReportRepository(db).list_success_date_slots()
    return success(data=[{"report_date": d.isoformat(), "time_slot": s} for d, s in pairs])


@router.post("/chat-analysis/module-status")
async def get_module_status(
    req: ModuleStatusRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ModuleStatusResponse]:
    """各报告模块是否有非空数据（供前端按需加载决策）。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    overview_json = report.overview_json or {}
    snap = report.staff_snapshot_json or {}
    has_timeout = (int(overview_json.get("timeout_count", 0)) + int(overview_json.get("unanswered_count", 0))) > 0
    has_staff = (
        bool(snap.get("exclusive", {}).get("departments"))
        or bool(snap.get("shared", {}).get("individual_contrib"))
        or bool(snap.get("unmatched_responders"))
    )

    def _ne(value: Optional[Dict[str, Any]]) -> bool:
        return bool(value)

    return success(
        data=ModuleStatusResponse(
            overview=_ne(report.overview_json),
            behavior=_ne(report.behavior_analysis_json),
            staff_timeliness=has_staff,
            customer_volume=_ne(report.customer_volume_json),
            demand=_ne(report.demand_analysis_json),
            sentiment=_ne(report.sentiment_analysis_json),
            service_quality=_ne(report.service_quality_json),
            product_issues=_ne(report.product_issues_json),
            risk=_ne(report.risk_analysis_json),
            segmentation=_ne(report.customer_segmentation_json),
            timeout=has_timeout,
        )
    )


@router.post("/chat-analysis/overview")
async def get_overview(req: OverviewRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """一览图 KPI（纯时长口径）。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.overview_json or {})


@router.post("/chat-analysis/behavior")
async def get_behavior(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """行为数据分析。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.behavior_analysis_json or {})


@router.post("/chat-analysis/staff-timeliness")
async def get_staff_timeliness(
    req: StaffTimelinessRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[StaffTimelinessResponse]:
    """员工时效分布（独占 / 共享双轨 + 未匹配回复人），支持 mode 过滤。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    snapshot = report.staff_snapshot_json or {}
    data: Dict[str, Any] = {
        "exclusive": dict(_EMPTY_EXCLUSIVE),
        "shared": dict(_EMPTY_SHARED),
        "unmatched_responders": [],
    }
    if isinstance(snapshot.get("exclusive"), dict):
        data["exclusive"] = {**data["exclusive"], **snapshot["exclusive"]}
    if isinstance(snapshot.get("shared"), dict):
        data["shared"] = {**data["shared"], **snapshot["shared"]}
    if isinstance(snapshot.get("unmatched_responders"), list):
        data["unmatched_responders"] = snapshot["unmatched_responders"]
    if req.mode == "exclusive":
        data["shared"] = dict(_EMPTY_SHARED)
    elif req.mode == "shared":
        data["exclusive"] = dict(_EMPTY_EXCLUSIVE)
    return success(data=StaffTimelinessResponse.model_validate(data))


@router.post("/chat-analysis/customer-volume")
async def get_customer_volume(
    req: CustomerVolumeRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[Dict[str, Any]]:
    """客户咨询量 TOP N。"""
    target = date.fromisoformat(req.report_date)
    repo = ChatAnalysisReportRepository(db)
    report = _require_succeeded(await repo.get_by_date_and_slot(target, req.time_slot), target, req.time_slot)
    top_n = req.top_n or DEFAULT_TOP_N
    items = await repo.aggregate_customer_volume(target, req.time_slot, top_n)
    return success(data={"items": items, "generated_at": report.generated_at})


@router.post("/chat-analysis/demand")
async def get_demand(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """诉求内容分析。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.demand_analysis_json or {})


@router.post("/chat-analysis/sentiment")
async def get_sentiment(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """客户情绪分析。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.sentiment_analysis_json or {})


@router.post("/chat-analysis/service-quality")
async def get_service_quality(
    req: ReportDateRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[Dict[str, Any]]:
    """服务效果分析。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.service_quality_json or {})


@router.post("/chat-analysis/product-issues")
async def get_product_issues(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """产品/活动问题。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.product_issues_json or {})


@router.post("/chat-analysis/risk")
async def get_risk(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """社群风险分析。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.risk_analysis_json or {})


@router.post("/chat-analysis/segmentation")
async def get_segmentation(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """客户分层画像。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    return success(data=report.customer_segmentation_json or {})


@router.post("/chat-analysis/markdown")
async def get_markdown(req: ReportDateRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[Dict[str, Any]]:
    """返回报告 Markdown 全文（供前端下载）。"""
    target = date.fromisoformat(req.report_date)
    report = _require_succeeded(
        await ChatAnalysisReportRepository(db).get_by_date_and_slot(target, req.time_slot),
        target,
        req.time_slot,
    )
    slot_suffix = "" if req.time_slot == "day" else f"_{req.time_slot}"
    return success(
        data={
            "markdown": report.report_markdown or "",
            "filename": f"chat_analysis_{target.isoformat()}{slot_suffix}.md",
        }
    )


@router.post("/chat-analysis/timeout-conversations")
async def get_timeout_conversations(
    req: TimeoutConversationsRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutConversationsResponse]:
    """超时（is_timeout）或未回复会话清单，支持分页。"""
    target = date.fromisoformat(req.report_date)
    repo = ChatAnalysisReportRepository(db)
    _require_succeeded(await repo.get_by_date_and_slot(target, req.time_slot), target, req.time_slot)
    events, total = await repo.list_timeout_conversations(target, req.time_slot, req.page, req.page_size)
    items = [
        TimeoutConversationItem(
            id=e.id,
            report_date=e.report_date.isoformat(),
            roomid=e.roomid,
            room_name=e.room_name,
            customer_wx_user_id=e.customer_wx_user_id,
            customer_name=e.customer_name,
            question_msgid=e.question_msgid,
            question_msgtime=e.question_msgtime,
            question_content=e.question_content,
            reply_msgid=e.reply_msgid,
            reply_msgtime=e.reply_msgtime,
            reply_duration_seconds=e.reply_duration_seconds,
            responder_type=e.responder_type,
            staff_id=e.staff_id,
            staff_name=e.staff_name,
            department_id=e.department_id,
            responsibility_mode=e.responsibility_mode,
            is_timeout=e.is_timeout,
        )
        for e in events
    ]
    return success(data=TimeoutConversationsResponse(items=items, page=req.page, page_size=req.page_size, total=total))


@router.post("/chat-analysis/timeout-conversations/export")
async def export_timeout_conversations_endpoint(
    req: TimeoutConversationExportRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutConversationExportResponse]:
    """超时会话 Excel 导出（全量不分页，xlsx 字节 base64 走统一响应）。"""
    target = date.fromisoformat(req.report_date)
    repo = ChatAnalysisReportRepository(db)
    _require_succeeded(await repo.get_by_date_and_slot(target, req.time_slot), target, req.time_slot)
    filename, content_base64 = await export_timeout_conversations(db, req.report_date, req.time_slot)
    return success(data=TimeoutConversationExportResponse(filename=filename, content_base64=content_base64))
