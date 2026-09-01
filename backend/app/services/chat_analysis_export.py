#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_export.py
# @Author: 万思磊
# @Date: 2026/8/6
# @Desc: 聊天分析报告 Excel 导出 — openpyxl 生成 xlsx → base64，统一 {code,msg,data} 响应

import base64
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Any, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.chat_analysis_report import ChatAnalysisReportRepository
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))

_HEADER_FILL = PatternFill(start_color="FF2D8CF0", end_color="FF2D8CF0", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFFFF", bold=True)
_HEADERS = ["群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时"]

# XML/openpyxl 非法控制字符（\x00-\x08、\x0b、\x0c、\x0e-\x1f；\t\n\r 合法保留）：
# 微信消息原文可能携带 \x0b 等控制符，未净化直接写单元格会抛 IllegalCharacterError
_ILLEGAL_XLSX_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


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
    """秒 → '未回复' / 'X分Y秒' / 'X时Y分'。"""
    if sec is None:
        return "未回复"
    if sec < 60:
        return f"{sec}秒"
    if sec < 3600:
        return f"{sec // 60}分{sec % 60}秒"
    return f"{sec // 3600}时{(sec % 3600) // 60}分"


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


def build_timeout_xlsx(events: List[Any]) -> bytes:
    """
    把超时会话事件列表渲染为 xlsx 字节（首行表头，列与前端表格一致，文本格式化）。

    所有文本单元格经 ``_sanitize_cell_text`` 净化非法控制字符，
    避免消息原文携带 \\x0b 等字符触发 IllegalCharacterError。

    :param events: ChatAnalysisReplyEvent 列表
    :type events: List[Any]
    :return: xlsx 文件字节
    :rtype: bytes
    """
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "超时会话"
    sheet.append(_HEADERS)
    for cell in sheet[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sanitized = 0
    for e in events:
        question_text = _sanitize_cell_text(e.question_content).replace("\n", " ")
        if question_text != (e.question_content or "").replace("\n", " "):
            sanitized += 1
        sheet.append(
            [
                _sanitize_cell_text(e.room_name or e.roomid or "-"),
                _sanitize_cell_text(e.customer_name or e.customer_wx_user_id or "-"),
                question_text,
                _format_msgtime(e.question_msgtime),
                _sanitize_cell_text(_format_responder(e)),
                _format_duration(e.reply_duration_seconds),
                _format_is_timeout(e),
            ]
        )
    if sanitized:
        logger.warning("超时会话导出净化了 {} 条含非法控制字符的消息文本", sanitized)
    # 列宽
    widths = [20, 16, 50, 18, 12, 14, 12]
    for idx, w in enumerate(widths, 1):
        sheet.column_dimensions[sheet.cell(row=1, column=idx).column_letter].width = w
    buf = BytesIO()
    workbook.save(buf)
    return buf.getvalue()


async def export_timeout_conversations(
    db: AsyncSession,
    report_date_str: str,
    time_slot: str,
) -> Tuple[str, str]:
    """
    导出某日某时段全部超时（is_timeout）或未回复会话为 xlsx，返回 (filename, content_base64)。

    :param report_date_str: 报告日期 ISO 字符串
    :param time_slot: day / evening / night
    :return: (文件名, xlsx 字节 base64)
    :rtype: Tuple[str, str]
    """
    from datetime import date as date_cls

    target = date_cls.fromisoformat(report_date_str)
    events = await ChatAnalysisReportRepository(db).list_all_timeout_conversations(target, time_slot)
    xlsx_bytes = build_timeout_xlsx(events)
    filename = f"timeout_conversations_{report_date_str}_{time_slot}.xlsx"
    content_base64 = base64.b64encode(xlsx_bytes).decode("ascii")
    return filename, content_base64


async def export_monthly_timeout_conversations(db: AsyncSession, report_month: str) -> Tuple[str, str]:
    """
    导出某月超时（is_timeout）或未回复会话为 xlsx（月报栏目口径：仅白天 09:00-18:30 时段）。

    列与格式化复用日报 ``build_timeout_xlsx``（提问时间含 MM-DD 可区分日期）。

    :param db: 数据库会话
    :param report_month: 报告月份 ``YYYY-MM``
    :return: (文件名, xlsx 字节 base64)
    :rtype: Tuple[str, str]
    """
    from calendar import monthrange
    from datetime import date as date_cls

    year_str, month_str = report_month.split("-")
    month_start = date_cls(int(year_str), int(month_str), 1)
    month_end = date_cls(month_start.year, month_start.month, monthrange(month_start.year, month_start.month)[1])
    events = await ChatAnalysisReportRepository(db).list_all_timeout_conversations_range(
        month_start, month_end, ("day",)
    )
    xlsx_bytes = build_timeout_xlsx(events)
    filename = f"timeout_conversations_{report_month}_day.xlsx"
    content_base64 = base64.b64encode(xlsx_bytes).decode("ascii")
    return filename, content_base64
