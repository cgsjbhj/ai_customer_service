#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告查询端点（全部 POST，受 get_current_user 保护；按 report_date + time_slot 查询）

from calendar import monthrange
from datetime import date
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.repositories.chat_analysis_report import (
    DEFAULT_TOP_N,
    MONTH_SLOT,
    ChatAnalysisReportRepository,
)
from app.schemas.chat_analysis_report import (
    CustomerVolumeRequest,
    GroupReplyStatsRequest,
    GroupReplyStatsResponse,
    ModuleStatusRequest,
    ModuleStatusResponse,
    MonthlyTimeoutConversationsRequest,
    MonthlyTimeoutExportRequest,
    OverviewRequest,
    ReportDateRequest,
    ReportShareRequest,
    ReportShareResponse,
    StaffTimelinessRequest,
    StaffTimelinessResponse,
    TimeoutConversationExportRequest,
    TimeoutConversationExportResponse,
    TimeoutConversationItem,
    TimeoutConversationsRequest,
    TimeoutConversationsResponse,
)
from app.schemas.common import ApiResponse, success
from app.services.chat_analysis_export import export_monthly_timeout_conversations, export_timeout_conversations
from app.services.chat_report_share_service import ChatReportShareService

router = APIRouter(tags=["chat-analysis"])

_EMPTY_EXCLUSIVE: Dict[str, Any] = {
    "coverage": {},
    "departments": [],
    "unassigned_department_staffs": [],
}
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


def _month_range(report_month: str) -> Tuple[date, date]:
    """
    解析 ``YYYY-MM`` 为 (月首日, 月末日)。

    :param report_month: 报告月份 ``YYYY-MM``
    :return: (月首日, 月末日)
    :rtype: Tuple[date, date]
    """
    year_str, month_str = report_month.split("-")
    month_start = date(int(year_str), int(month_str), 1)
    return month_start, date(month_start.year, month_start.month, monthrange(month_start.year, month_start.month)[1])


def _to_timeout_item(e: Any) -> TimeoutConversationItem:
    """
    事件 ORM → 清单响应项（单日/月度端点共用映射）。

    :param e: ChatAnalysisReplyEvent
    :return: 清单响应项
    :rtype: TimeoutConversationItem
    """
    return TimeoutConversationItem(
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


@router.post("/chat-analysis/dates")
async def list_report_dates(
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[list[Dict[str, str]]]:
    """返回含成功报告的 (日期, 时段) 列表（倒序，排除 month 槽）。"""
    pairs = await ChatAnalysisReportRepository(db).list_success_date_slots()
    return success(data=[{"report_date": d.isoformat(), "time_slot": s} for d, s in pairs])


@router.post("/chat-analysis/monthly-dates")
async def list_monthly_report_dates(
    db: AsyncSession = Depends(get_db),
) -> ApiResponse[list[Dict[str, str]]]:
    """
    返回已生成月报的 (月份, 月末日期) 列表（倒序），供报告页月报 Tab 构建可选月份。
    """
    month_ends = await ChatAnalysisReportRepository(db).list_success_month_reports()
    return success(
        data=[{"report_month": f"{d.year:04d}-{d.month:02d}", "report_date": d.isoformat()} for d in month_ends]
    )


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
            service_quality=_ne(report.service_quality_json),
            product_issues=_ne(report.product_issues_json),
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


@router.post("/chat-analysis/group-reply-stats")
async def get_group_reply_stats(
    req: GroupReplyStatsRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[GroupReplyStatsResponse]:
    """员工群回复统计（全群口径，不区分绑定关系）。报告未生成时返回空列表而非 404。"""
    target = date.fromisoformat(req.report_date)
    items = await ChatAnalysisReportRepository(db).get_group_reply_stats(target, req.time_slot)
    return success(data=GroupReplyStatsResponse(items=items))


@router.post("/chat-analysis/share")
async def share_report(req: ReportShareRequest, db: AsyncSession = Depends(get_db)) -> ApiResponse[ReportShareResponse]:
    """签发（或复用）报告分享链接；报告未生成/未成功返回业务错误。"""
    share_url, reused = await ChatReportShareService(db).create_or_reuse(req.report_date, req.time_slot)
    return success(data=ReportShareResponse(share_url=share_url, reused=reused))


@router.post("/chat-analysis/share/push")
async def push_report_share(
    req: ReportShareRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ReportShareResponse]:
    """签发（或复用）分享链接并经企微推送；推送失败仍返回链接。"""
    service = ChatReportShareService(db)
    share_url, reused = await service.create_or_reuse(req.report_date, req.time_slot)
    await service.send_share_push(req.report_date, req.time_slot, share_url)
    return success(data=ReportShareResponse(share_url=share_url, reused=reused))


@router.post("/chat-analysis/timeout-conversations")
async def get_timeout_conversations(
    req: TimeoutConversationsRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutConversationsResponse]:
    """超时（is_timeout）或未回复会话清单，支持分页。"""
    target = date.fromisoformat(req.report_date)
    repo = ChatAnalysisReportRepository(db)
    _require_succeeded(await repo.get_by_date_and_slot(target, req.time_slot), target, req.time_slot)
    events, total = await repo.list_timeout_conversations(target, req.time_slot, req.page, req.page_size)
    items = [_to_timeout_item(e) for e in events]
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


@router.post("/chat-analysis/monthly-timeout-conversations")
async def get_monthly_timeout_conversations(
    req: MonthlyTimeoutConversationsRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutConversationsResponse]:
    """月报超时会话清单（规则同日报：is_timeout 或未回复；仅统计白天 09:00-18:30 时段），支持分页。"""
    month_start, month_end = _month_range(req.report_month)
    repo = ChatAnalysisReportRepository(db)
    _require_succeeded(await repo.get_by_date_and_slot(month_end, MONTH_SLOT), month_end, MONTH_SLOT)
    events, total = await repo.list_timeout_conversations_range(
        month_start, month_end, ("day",), req.page, req.page_size
    )
    items = [_to_timeout_item(e) for e in events]
    return success(data=TimeoutConversationsResponse(items=items, page=req.page, page_size=req.page_size, total=total))


@router.post("/chat-analysis/monthly-timeout-conversations/export")
async def export_monthly_timeout_conversations_endpoint(
    req: MonthlyTimeoutExportRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[TimeoutConversationExportResponse]:
    """月报超时会话 Excel 导出（月区间 + day 槽全量，xlsx 字节 base64 走统一响应）。"""
    month_start, month_end = _month_range(req.report_month)
    repo = ChatAnalysisReportRepository(db)
    _require_succeeded(await repo.get_by_date_and_slot(month_end, MONTH_SLOT), month_end, MONTH_SLOT)
    filename, content_base64 = await export_monthly_timeout_conversations(db, req.report_month)
    return success(data=TimeoutConversationExportResponse(filename=filename, content_base64=content_base64))
