#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_export.py
# @Author: 万思磊
# @Date: 2026/8/6
# @Desc: 聊天分析报告统一栏目导出 — openpyxl 按 module 生成 xlsx（all=多 sheet）→ base64，
#        统一 {code,msg,data} 响应；客户端筛选栏目按与前端同口径服务端过滤（导出所见即所得）

import base64
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.chat_analysis_report import ChatAnalysisReportRepository
from app.repositories.department import DepartmentRepository
from app.services.chat_analysis_demand import (
    group_demands_by_owner_department,
    map_roomid_to_owner_departments,
)
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))

_HEADER_FILL = PatternFill(start_color="FF2D8CF0", end_color="FF2D8CF0", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFFFF", bold=True)
_TIMEOUT_HEADERS = ["群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时"]

# XML/openpyxl 非法控制字符（\x00-\x08、\x0b、\x0c、\x0e-\x1f；\t\n\r 合法保留）：
# 微信消息原文可能携带 \x0b 等控制符，未净化直接写单元格会抛 IllegalCharacterError
_ILLEGAL_XLSX_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# 栏目标识 → 中文栏目名（sheet 名 / 文件名）
MODULE_TITLES: Dict[str, str] = {
    "overview": "一览图KPI",
    "staff-timeliness": "员工时效分布",
    "group-reply-stats": "员工群回复统计",
    "timeout": "超时会话清单",
    "behavior": "行为数据",
    "requirement": "需求分析清单",
    "demand": "诉求内容分析",
    "service-quality": "服务效果分析",
    "product-issues": "产品活动问题",
    "customer-volume": "客户咨询量TOP",
    "minutes": "实施回访纪要",
}

# 日报全部可导出栏目（顺序即 sheet 顺序）；月报子集在 schemas.MONTHLY_EXPORT_MODULES 定义
DAILY_EXPORT_MODULE_ORDER: Tuple[str, ...] = (
    "overview",
    "staff-timeliness",
    "group-reply-stats",
    "timeout",
    "behavior",
    "requirement",
    "demand",
    "service-quality",
    "product-issues",
    "customer-volume",
    "minutes",
)

_BUCKET_LABELS: Dict[str, str] = {
    "under_1": "1分钟内",
    "1_5": "1-5分钟",
    "5_15": "5-15分钟",
    "15_30": "15-30分钟",
    "over_30": "30分钟以上",
    "unanswered": "未回复",
}

_SQ_CATEGORY_LABELS: Dict[str, str] = {
    "unresolved": "未解决",
    "repeat_question": "重复追问",
    "vague_answer": "答复含糊",
    "shirk": "推诿",
    "knowledge_gap": "知识盲区",
    "slow_handling": "处理慢",
}

_PI_KIND_LABELS: Dict[str, str] = {
    "product_pain": "产品痛点",
    "activity_bug": "活动bug",
    "copy_ambiguity": "文案歧义",
    "feature_gap": "功能缺失",
}

_SEVERITY_LABELS: Dict[str, str] = {"low": "低", "medium": "中", "high": "高"}


@dataclass
class ExportFilters:
    """统一导出筛选参数（与前端各栏目筛选控件同口径）。"""

    keyword: Optional[str] = None
    responder: Optional[str] = None
    status: Optional[str] = None
    group: Optional[str] = None
    priority: Optional[str] = None
    biz_module: Optional[str] = None
    demand_group: Optional[str] = None
    demand_category: Optional[str] = None
    category: Optional[str] = None
    department: Optional[str] = None
    text: Optional[str] = None


@dataclass
class ExportContext:
    """单次导出上下文：报告定位 + 数据访问 + 筛选。"""

    db: AsyncSession
    repo: ChatAnalysisReportRepository
    report: Any
    filters: ExportFilters = field(default_factory=ExportFilters)
    # 单日定位（日报模式）
    target: Optional[date] = None
    time_slot: str = "day"
    # 月度区间（月报模式）
    month_range: Optional[Tuple[date, date]] = None

    @property
    def is_monthly(self) -> bool:
        """是否月报模式。"""
        return self.month_range is not None

    @property
    def date_label(self) -> str:
        """文件名日期段：日报 `2026-09-21_白天` / 月报 `2026-08_月报`。"""
        if self.is_monthly:
            month_end = self.month_range[1]  # type: ignore[index]
            return f"{month_end.year:04d}-{month_end.month:02d}_月报"
        slot_label = {"day": "白天", "evening": "晚间", "night": "凌晨"}.get(self.time_slot, self.time_slot)
        return f"{self.target.isoformat()}_{slot_label}"  # type: ignore[union-attr]


@dataclass
class SheetDef:
    """一个栏目的工作表定义（标题 + 表头 + 行）。"""

    title: str
    headers: List[str]
    rows: List[List[Any]]


def _sanitize_cell_text(value: Any) -> str:
    """
    剔除 openpyxl/XML 非法控制字符（以空格替换，保持分隔可读）。

    :param value: 原始单元格值（None 转空串）
    :type value: Any
    :return: 可安全写入 xlsx 的文本
    :rtype: str
    """
    if value is None:
        return ""
    return _ILLEGAL_XLSX_CHARS_RE.sub(" ", str(value))


def _format_msgtime(ms: Optional[int]) -> str:
    """毫秒时间戳 → 'MM-DD HH:mm:ss'。"""
    if not ms:
        return "-"
    d = datetime.fromtimestamp(ms / 1000, tz=CST)
    return d.strftime("%m-%d %H:%M:%S")


def _format_duration(sec: Optional[int]) -> str:
    """秒 → '未回复' / '<1分钟' / 'X分钟' / 'X时Y分'（分钟粒度，不出现秒；向上取整）。"""
    if sec is None:
        return "未回复"
    if sec < 60:
        return "<1分钟"
    minutes = (sec + 59) // 60
    if minutes < 60:
        return f"{minutes}分钟"
    return f"{minutes // 60}时{minutes % 60}分"


def _duration_minutes(sec: Optional[float]) -> Any:
    """
    秒 → 分钟整数（向上取整，与 _format_duration 同粒度），供导出时长数值列使用。

    :param sec: 秒数（None → "-"）
    :type sec: Optional[float]
    :return: 分钟整数或 "-"
    :rtype: Any
    """
    if sec is None:
        return "-"
    return (int(round(float(sec))) + 59) // 60


def _format_responder(event: Any) -> str:
    """回复人：机器人/员工名/-。"""
    if getattr(event, "responder_type", None) == 1:
        return "机器人"
    return getattr(event, "staff_name", None) or "-"


def _format_is_timeout(event: Any) -> str:
    """是否超时：未回复/是/否（纯时长单一口径）。"""
    if getattr(event, "reply_duration_seconds", None) is None:
        return "未回复"
    return "是" if getattr(event, "is_timeout", False) else "否"


def _match_text(needle: Optional[str], *fields: Any) -> bool:
    """
    通用关键字匹配（与前端客户端筛选同口径：任一字段子串命中即通过；空关键字恒通过）。

    :param needle: 关键字
    :param fields: 参与匹配的字段值
    :return: 是否命中
    :rtype: bool
    """
    if not needle:
        return True
    needle_lc = needle.strip().lower()
    if not needle_lc:
        return True
    return any(needle_lc in str(f or "").lower() for f in fields)


def _append_sheet(workbook: Workbook, sheet_def: SheetDef) -> None:
    """
    把工作表定义写入工作簿（首行表头蓝底白字 + 默认列宽）。

    :param workbook: 工作簿
    :param sheet_def: 工作表定义
    :return: None
    :rtype: None
    """
    sheet = workbook.create_sheet(title=sheet_def.title)
    sheet.append(sheet_def.headers)
    for cell in sheet[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in sheet_def.rows:
        sheet.append([_sanitize_cell_text(v) for v in row])
    for idx in range(1, len(sheet_def.headers) + 1):
        sheet.column_dimensions[sheet.cell(row=1, column=idx).column_letter].width = 18


def _build_overview_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """一览图 KPI → 指标/数值 + 分桶分布。"""
    overview = ctx.report.overview_json or {}
    if not overview:
        return None
    rows: List[List[Any]] = [
        ["总回合数", overview.get("total_turns", 0)],
        ["平均等待(分钟)", _duration_minutes(overview.get("avg_reply_seconds") or 0)],
        ["已回复数", overview.get("answered_count", 0)],
        ["超时数", overview.get("timeout_count", 0)],
        ["超时率", overview.get("timeout_rate", 0)],
        ["未回复数", overview.get("unanswered_count", 0)],
        ["客户数", overview.get("customer_count", 0)],
        ["员工数", overview.get("staff_count", 0)],
    ]
    buckets = overview.get("buckets") or {}
    for name, count in buckets.items():
        rows.append([f"分桶-{_BUCKET_LABELS.get(name, name)}", count])
    return SheetDef(title=MODULE_TITLES["overview"], headers=["指标", "数值"], rows=rows)


def _build_staff_timeliness_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """员工时效分布（独占/共享双轨 + 未匹配回复人）→ 单 sheet 带轨道路径列。"""
    snapshot = ctx.report.staff_snapshot_json or {}
    headers = [
        "轨道",
        "部门",
        "员工",
        "回复量(去重群数)",
        "发送消息量",
        "平均等待(分钟)",
        "P50(分钟)",
        "P90(分钟)",
        "超时数",
        "超时率",
        "未回复/漏接",
    ]
    rows: List[List[Any]] = []
    exclusive = snapshot.get("exclusive") or {}
    for dept in exclusive.get("departments") or []:
        dept_name = dept.get("department_name") or "未分配部门"
        for s in dept.get("staffs") or []:
            if not _match_text(ctx.filters.department, dept_name):
                continue
            if not _match_text(ctx.filters.text, s.get("staff_name"), s.get("responder_wx_user_id")):
                continue
            rows.append(
                [
                    "独占",
                    dept_name,
                    s.get("staff_name") or "-",
                    s.get("replied_room_count", 0),
                    s.get("message_count", 0),
                    _duration_minutes(s.get("avg_reply_seconds") or 0),
                    _duration_minutes(s.get("median_reply_seconds")),
                    _duration_minutes(s.get("p90_reply_seconds")),
                    s.get("timeout_count", 0),
                    s.get("timeout_rate", 0),
                    s.get("miss_count", 0),
                ]
            )
    for s in exclusive.get("unassigned_department_staffs") or []:
        if not _match_text(ctx.filters.department, "未分配部门") and ctx.filters.department:
            continue
        if not _match_text(ctx.filters.text, s.get("staff_name"), s.get("responder_wx_user_id")):
            continue
        rows.append(
            [
                "独占",
                "未分配部门",
                s.get("staff_name") or "-",
                s.get("replied_room_count", 0),
                s.get("message_count", 0),
                _duration_minutes(s.get("avg_reply_seconds") or 0),
                _duration_minutes(s.get("median_reply_seconds")),
                _duration_minutes(s.get("p90_reply_seconds")),
                s.get("timeout_count", 0),
                s.get("timeout_rate", 0),
                s.get("miss_count", 0),
            ]
        )
    shared = snapshot.get("shared") or {}
    for s in shared.get("individual_contrib") or []:
        if not _match_text(ctx.filters.text, s.get("staff_name"), s.get("responder_wx_user_id")):
            continue
        rows.append(
            [
                "共享",
                "-",
                s.get("staff_name") or "-",
                s.get("replied_room_count", 0),
                s.get("message_count", 0),
                _duration_minutes(s.get("avg_reply_seconds") or 0),
                _duration_minutes(s.get("median_reply_seconds")),
                _duration_minutes(s.get("p90_reply_seconds")),
                s.get("timeout_count", 0),
                s.get("timeout_rate", 0),
                "-",
            ]
        )
    for u in snapshot.get("unmatched_responders") or []:
        if not _match_text(ctx.filters.text, u.get("responder_wx_user_id")):
            continue
        rows.append(
            [
                "未匹配",
                "-",
                u.get("responder_wx_user_id") or "-",
                u.get("replied_room_count", 0),
                u.get("message_count", 0),
                "-",
                "-",
                "-",
                "-",
                "-",
                "-",
            ]
        )
    if not snapshot:
        return None
    return SheetDef(title=MODULE_TITLES["staff-timeliness"], headers=headers, rows=rows)


def _build_group_reply_stats_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """员工群回复统计（全群口径）。"""
    payload = ctx.report.group_reply_stats_json or {}
    items = payload.get("items") or []
    rows: List[List[Any]] = []
    for it in items:
        dept_name = it.get("department_name") or "未分配部门"
        if not _match_text(ctx.filters.department, dept_name):
            continue
        if not _match_text(ctx.filters.text, it.get("staff_name"), it.get("responder_wx_user_id")):
            continue
        rows.append(
            [dept_name, it.get("staff_name") or "-", it.get("replied_room_count", 0), it.get("message_count", 0)]
        )
    if not rows:
        return None
    return SheetDef(
        title=MODULE_TITLES["group-reply-stats"], headers=["部门", "员工", "回复量(群)", "发送消息总数"], rows=rows
    )


async def _build_timeout_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """超时会话清单（服务端筛选，与查询接口共用 repo 条件）。"""
    f = ctx.filters
    if ctx.is_monthly:
        month_start, month_end = ctx.month_range  # type: ignore[misc]
        events = await ctx.repo.list_all_timeout_conversations_range(
            month_start, month_end, ("day",), keyword=f.keyword, responder=f.responder, status=f.status
        )
    else:
        events = await ctx.repo.list_all_timeout_conversations(
            ctx.target,  # type: ignore[arg-type]
            ctx.time_slot,
            keyword=f.keyword,
            responder=f.responder,
            status=f.status,
        )
    if not events:
        return None
    rows = [
        [
            e.room_name or e.roomid or "-",
            e.customer_name or e.customer_wx_user_id or "-",
            (e.question_content or "").replace("\n", " "),
            _format_msgtime(e.question_msgtime),
            _format_responder(e),
            _format_duration(e.reply_duration_seconds),
            _format_is_timeout(e),
        ]
        for e in events
    ]
    return SheetDef(title=MODULE_TITLES["timeout"], headers=list(_TIMEOUT_HEADERS), rows=rows)


def _build_behavior_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """行为数据 → 指标汇总 + 发言时段分布 + 客户活跃分层。"""
    behavior = ctx.report.behavior_analysis_json or {}
    if not behavior:
        return None
    rows: List[List[Any]] = [
        ["客户消息总数", behavior.get("customer_message_count", 0)],
        ["@客服次数", behavior.get("at_service_count", 0)],
    ]
    for slot, stat in (behavior.get("slot_distribution") or {}).items():
        rows.append([f"发言时段-{slot}", f"{stat.get('count', 0)} ({stat.get('percent', 0)}%)"])
    layers = behavior.get("customer_active_layers") or {}
    rows.append(["活跃客户(≥10条)", layers.get("active", 0)])
    rows.append(["常规客户(3-9条)", layers.get("regular", 0)])
    rows.append(["低频客户(<3条)", layers.get("lurker", 0)])
    return SheetDef(title=MODULE_TITLES["behavior"], headers=["指标", "数值"], rows=rows)


def _build_requirement_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """需求分析清单（按组分块；group/priority/biz_module/text 筛选同前端口径）。"""
    payload = ctx.report.requirement_analysis_json or {}
    groups = payload.get("groups") or []
    f = ctx.filters
    rows: List[List[Any]] = []
    for group in groups:
        group_name = group.get("group_name") or "待定"
        if f.group and group_name != f.group:
            continue
        for item in group.get("items") or []:
            if f.priority and item.get("priority") != f.priority:
                continue
            if f.biz_module and (item.get("module") or "") != f.biz_module:
                continue
            customers = item.get("customers") or []
            customer_parts = []
            for c in customers:
                c_name = c.get("customer_name") or c.get("customer_wx_user_id") or "-"
                c_room = c.get("room_name") or c.get("roomid") or "-"
                customer_parts.append(f"{c_name}({c_room})")
            customer_text = "；".join(customer_parts)
            if not _match_text(
                f.text, item.get("issue_summary"), item.get("requirement"), customer_text, item.get("module")
            ):
                continue
            rows.append(
                [
                    group_name,
                    (item.get("issue_summary") or "").replace("\n", " "),
                    (item.get("requirement") or "").replace("\n", " "),
                    item.get("priority", "P3"),
                    item.get("module", ""),
                    customer_text,
                ]
            )
    if not rows:
        return None
    return SheetDef(
        title=MODULE_TITLES["requirement"],
        headers=["组", "客户问题汇总", "提炼需求", "优先级", "模块", "来源客户"],
        rows=rows,
    )


async def _build_demand_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """
    诉求内容分析（按群负责人所属组别分组；demand_group/demand_category 筛选同前端口径）。

    :param ctx: 导出上下文
    :type ctx: ExportContext
    :return: 工作表定义；无诉求条目（或筛选后为空）时 None
    :rtype: Optional[SheetDef]
    """
    payload = ctx.report.demand_analysis_json or {}
    demands = payload.get("demands") or []
    if not demands:
        return None
    roomids = sorted({str(d.get("roomid")) for d in demands if isinstance(d, dict) and d.get("roomid")})
    room_dept = await map_roomid_to_owner_departments(ctx.db, roomids)
    dept_order = [d.name for d in await DepartmentRepository(ctx.db).list_active()]
    grouped = group_demands_by_owner_department(payload, room_dept, dept_order)
    f = ctx.filters
    rows: List[List[Any]] = []
    for group in grouped.groups:
        if f.demand_group and group.group_name != f.demand_group:
            continue
        for item in group.items:
            if f.demand_category and item.category != f.demand_category:
                continue
            customer_text = f"{item.customer_name or '-'}({item.room_name or item.roomid or '-'})"
            rows.append(
                [
                    group.group_name,
                    item.category_label,
                    (item.title or "").replace("\n", " "),
                    (item.detail or "").replace("\n", " "),
                    customer_text,
                ]
            )
    if not rows:
        return None
    return SheetDef(
        title=MODULE_TITLES["demand"],
        headers=["组别", "诉求分类", "诉求标题", "说明", "来源客户"],
        rows=rows,
    )


def _build_service_quality_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """服务效果分析（汇总 + 问题清单；category/text 筛选）。"""
    payload = ctx.report.service_quality_json or {}
    if not payload:
        return None
    issues = payload.get("issues") or []
    f = ctx.filters
    rows: List[List[Any]] = [
        ["一次性解决率", payload.get("resolution_rate") if payload.get("resolution_rate") is not None else "-"],
        ["闭环数", payload.get("closed_loop_count", 0)],
        ["未闭环数", payload.get("unresolved_count", 0)],
    ]
    for item in issues:
        category = item.get("category") or ""
        if f.category and category != f.category:
            continue
        if not _match_text(f.text, item.get("description"), item.get("staff_name")):
            continue
        rows.append(
            [
                f"问题-{_SQ_CATEGORY_LABELS.get(category, category)}",
                (item.get("description") or "").replace("\n", " "),
                item.get("staff_name") or "-",
            ]
        )
    for shortcoming in payload.get("script_shortcomings") or []:
        if not _match_text(f.text, shortcoming):
            continue
        rows.append(["话术短板", str(shortcoming).replace("\n", " "), "-"])
    return SheetDef(title=MODULE_TITLES["service-quality"], headers=["类型", "描述", "员工"], rows=rows)


def _build_product_issues_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """产品/活动问题（category=kind / text 筛选）。"""
    payload = ctx.report.product_issues_json or {}
    items = payload.get("items") or []
    f = ctx.filters
    rows: List[List[Any]] = []
    for item in items:
        kind = item.get("kind") or ""
        if f.category and kind != f.category:
            continue
        if not _match_text(f.text, item.get("title"), item.get("detail")):
            continue
        rows.append(
            [
                _PI_KIND_LABELS.get(kind, kind),
                (item.get("title") or "").replace("\n", " "),
                (item.get("detail") or "").replace("\n", " "),
                _SEVERITY_LABELS.get(item.get("severity", ""), item.get("severity", "")),
            ]
        )
    if not rows:
        return None
    return SheetDef(title=MODULE_TITLES["product-issues"], headers=["类型", "标题", "改进建议", "严重度"], rows=rows)


def _build_customer_volume_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """客户咨询量 TOP（text 筛选匹配客户名/企微id）。"""
    payload = ctx.report.customer_volume_json or {}
    items = payload.get("items") or []
    f = ctx.filters
    rows: List[List[Any]] = []
    for rank, item in enumerate(items, 1):
        if not _match_text(f.text, item.get("customer_name"), item.get("customer_wx_user_id")):
            continue
        rows.append(
            [rank, item.get("customer_name") or item.get("customer_wx_user_id") or "-", item.get("turn_count", 0)]
        )
    if not rows:
        return None
    return SheetDef(title=MODULE_TITLES["customer-volume"], headers=["排名", "客户", "咨询量(回合数)"], rows=rows)


def _build_minutes_sheet(ctx: ExportContext) -> Optional[SheetDef]:
    """
    实施/回访纪要扁平表（组 | 姓名 | 类型 | 四节 | 五段点评合并列 | 原文摘要）。

    点评列把五段合并为一列（月报条目无点评，列为空）；text 筛选匹配组/姓名/基本信息。
    """
    payload = ctx.report.minutes_json or {}
    f = ctx.filters
    rows: List[List[Any]] = []
    for group in payload.get("groups") or []:
        group_name = str(group.get("group_name") or "-")
        for member in group.get("members") or []:
            staff_name = str(member.get("staff_name") or "-")
            for item in member.get("items") or []:
                if not _match_text(f.text, group_name, staff_name, item.get("base_info")):
                    continue
                comment = item.get("comment") if isinstance(item.get("comment"), dict) else None
                comment_parts = []
                if comment:
                    for key, label in (
                        ("problem_solution", "问题/方案"),
                        ("today_work", "当日工作"),
                        ("boss_view", "老板视角"),
                        ("anomaly", "异常"),
                        ("tip", "提示"),
                    ):
                        text = str(comment.get(key) or "").strip()
                        if text:
                            comment_parts.append(f"{label}：{text}")
                original = "\n".join(
                    part
                    for part in (
                        str(item.get("base_info") or "").strip(),
                        str(item.get("today_work") or "").strip(),
                        str(item.get("issues") or "").strip(),
                        str(item.get("tomorrow_plan") or "").strip(),
                    )
                    if part
                )
                rows.append(
                    [
                        group_name,
                        staff_name,
                        str(item.get("type_label") or item.get("type") or "-"),
                        _sanitize_cell_text(item.get("base_info")),
                        _sanitize_cell_text(item.get("today_work")),
                        _sanitize_cell_text(item.get("issues")),
                        _sanitize_cell_text(item.get("tomorrow_plan")),
                        _sanitize_cell_text("\n".join(comment_parts)),
                        _sanitize_cell_text(original[:200] + ("…" if len(original) > 200 else "")),
                    ]
                )
    if not rows:
        return None
    return SheetDef(
        title=MODULE_TITLES["minutes"],
        headers=[
            "组",
            "姓名",
            "纪要类型",
            "基本信息",
            "今日重点工作内容",
            "客户问题及方案",
            "明日计划",
            "五段点评",
            "原文摘要",
        ],
        rows=rows,
    )


async def _build_module_sheet(ctx: ExportContext, module: str) -> Optional[SheetDef]:
    """
    构建单个栏目的工作表定义（无数据返回 None，由调用方跳过）。

    :param ctx: 导出上下文
    :param module: 栏目标识
    :return: 工作表定义；栏目无数据时 None
    :rtype: Optional[SheetDef]
    """
    if module == "timeout":
        return await _build_timeout_sheet(ctx)
    if module == "demand":
        return await _build_demand_sheet(ctx)
    builders = {
        "overview": _build_overview_sheet,
        "staff-timeliness": _build_staff_timeliness_sheet,
        "group-reply-stats": _build_group_reply_stats_sheet,
        "behavior": _build_behavior_sheet,
        "requirement": _build_requirement_sheet,
        "service-quality": _build_service_quality_sheet,
        "product-issues": _build_product_issues_sheet,
        "customer-volume": _build_customer_volume_sheet,
        "minutes": _build_minutes_sheet,
    }
    builder = builders.get(module)
    if builder is None:
        return None
    return builder(ctx)


async def export_report_module(
    db: AsyncSession,
    report_date_str: Optional[str] = None,
    time_slot: str = "day",
    report_month: Optional[str] = None,
    module: str = "all",
    filters: Optional[ExportFilters] = None,
    monthly_modules: Optional[Tuple[str, ...]] = None,
) -> Tuple[str, str]:
    """
    统一栏目导出：按 module 生成单 sheet xlsx；module=all 时生成多 sheet 单工作簿（跳过空栏目）。

    报告不存在/未生成/全部栏目无数据时返回 ("", "")，由调用方（端点）分流为业务错误。

    :param db: 数据库会话
    :param report_date_str: 报告日期 ISO 字符串（日报模式）
    :param time_slot: 时段（日报模式）
    :param report_month: 报告月份 ``YYYY-MM``（月报模式，与 report_date_str 二选一）
    :param module: 栏目标识或 all
    :param filters: 筛选参数（与前端同口径）
    :param monthly_modules: 月报允许的栏目集合（module=all 时过滤为月报子集）
    :return: (文件名, xlsx 字节 base64)；无可导出内容时 ("", "")
    :rtype: Tuple[str, str]
    """
    from calendar import monthrange

    ctx = ExportContext(
        db=db,
        repo=ChatAnalysisReportRepository(db),
        report=None,  # type: ignore[arg-type]
        filters=filters or ExportFilters(),
    )
    if report_month:
        year_str, month_str = report_month.split("-")
        month_start = date(int(year_str), int(month_str), 1)
        month_end = date(month_start.year, month_start.month, monthrange(month_start.year, month_start.month)[1])
        ctx.month_range = (month_start, month_end)
        ctx.target = month_end
        ctx.time_slot = "month"
        report = await ctx.repo.get_by_date_and_slot(month_end, "month")
    else:
        ctx.target = date.fromisoformat(report_date_str or "")
        ctx.time_slot = time_slot
        report = await ctx.repo.get_by_date_and_slot(ctx.target, time_slot)
    if report is None or report.status != "succeeded":
        return "", ""
    ctx.report = report
    modules: List[str] = list(DAILY_EXPORT_MODULE_ORDER) if module == "all" else [module]
    if ctx.is_monthly and monthly_modules is not None:
        modules = [m for m in modules if m in monthly_modules]
    workbook = Workbook()
    workbook.remove(workbook.active)
    built = 0
    for mod in modules:
        sheet_def = await _build_module_sheet(ctx, mod)
        if sheet_def is None:
            continue
        _append_sheet(workbook, sheet_def)
        built += 1
    if built == 0:
        return "", ""
    module_label = "全量导出" if module == "all" else MODULE_TITLES.get(module, module)
    filename = f"chat_report_{ctx.date_label}_{module_label}.xlsx"
    buf = BytesIO()
    workbook.save(buf)
    logger.info("报告栏目导出完成 date_label={} module={} sheets={}", ctx.date_label, module, built)
    return filename, base64.b64encode(buf.getvalue()).decode("ascii")


def build_timeout_xlsx(events: List[Any]) -> bytes:
    """
    把超时会话事件列表渲染为 xlsx 字节（兼容保留：单栏目构建入口，列与前端表格一致）。

    :param events: ChatAnalysisReplyEvent 列表
    :type events: List[Any]
    :return: xlsx 文件字节
    :rtype: bytes
    """
    sheet_def = SheetDef(
        title=MODULE_TITLES["timeout"],
        headers=list(_TIMEOUT_HEADERS),
        rows=[
            [
                e.room_name or e.roomid or "-",
                e.customer_name or e.customer_wx_user_id or "-",
                (e.question_content or "").replace("\n", " "),
                _format_msgtime(e.question_msgtime),
                _format_responder(e),
                _format_duration(e.reply_duration_seconds),
                _format_is_timeout(e),
            ]
            for e in events
        ],
    )
    workbook = Workbook()
    workbook.remove(workbook.active)
    _append_sheet(workbook, sheet_def)
    buf = BytesIO()
    workbook.save(buf)
    return buf.getvalue()
