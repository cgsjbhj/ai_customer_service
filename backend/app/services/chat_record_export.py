#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_record_export.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: 群聊记录 Excel 导出 — 复刻 timeout-conversation-excel-export 范式
#        openpyxl 生成 xlsx → base64，统一 {code,msg,data:{filename,content_base64}} 响应

import base64
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import List, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DELETE_ILLEGAL_XML_CHARS
from app.models.chat_record import ChatRecordDay
from app.repositories.chat_record import ChatRecordRepository

# 东八区
CST = timezone(timedelta(hours=8))

# 表头样式 — 蓝底白字，复刻 chat_analysis_export._HEADER_FILL / _HEADER_FONT
_HEADER_FILL = PatternFill(start_color="FF2D8CF0", end_color="FF2D8CF0", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFFFF", bold=True)
_HEADERS = [
    "序号",
    "群名称",
    "采集日期",
    "发送人",
    "发送人类型",
    "发送内容",
    "消息时间",
]
_COLUMN_WIDTHS = [8, 24, 14, 18, 12, 50, 20]

# 发送人类型枚举（与 chat_analysis_pairing.SENDER_TYPE_* 对齐）
_SENDER_TYPE_LABELS = {1: "机器人", 2: "员工", 3: "客户"}


def _sanitize_excel(value: str) -> str:
    """
    删除字符串中的非法 XML 控制字符（保留制表符、换行符、回车符），避免 openpyxl 写 xlsx 时抛 IllegalCharacterError。

    :param value: 待写入 Excel 单元格的字符串
    :type value: str
    :return: 剔除非法控制字符后的字符串
    :rtype: str
    """
    return value.translate(DELETE_ILLEGAL_XML_CHARS)


def _format_msgtime(ms: object) -> str:
    """
    毫秒时间戳 → 东八区 'YYYY-MM-DD HH:MM:SS'。

    与 chat_record.py 端点的 _format_msgtime 同格式（YYYY-MM-DD HH:MM:SS），
    MUST NOT 误用 chat_analysis_export 的 'MM-DD HH:mm:ss' 版本。

    :param ms: 消息毫秒时间戳，空值返回空串
    :type ms: object
    :return: 格式化时间字符串
    :rtype: str
    """
    if not ms:
        return ""
    dt = datetime.fromtimestamp(int(ms) / 1000, tz=CST)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _format_sender_name(message: dict) -> str:
    """
    发送人：发送人名称 → 发送人 ID → '-'

    :param message: messages_json 中的单条消息
    :type message: dict
    :return: 发送人列文本
    :rtype: str
    """
    return message.get("from_user_name") or message.get("from_user") or "-"


def _format_sender_type(sender_type: object) -> str:
    """
    发送人类型：1→机器人 / 2→员工 / 3→客户 / 其他→未知

    :param sender_type: 消息发送人类型（int 或可转 int 的字符串）
    :type sender_type: object
    :return: 发送人类型列文本
    :rtype: str
    """
    return _SENDER_TYPE_LABELS.get(int(sender_type or 0), "未知")


def _format_content(message: dict) -> str:
    """
    发送内容：image 消息填 image_url（为空填 '-'）；
    非 image 消息填 content 原值（为空留空串，不自造【表情】【文件】等占位）。

    :param message: messages_json 中的单条消息
    :type message: dict
    :return: 发送内容列文本
    :rtype: str
    """
    if message.get("msgtype") == "image":
        return message.get("image_url") or "-"
    return message.get("content") or ""


def build_chat_record_xlsx(rows: List[ChatRecordDay]) -> bytes:
    """
    把当日全部群日记录渲染为 xlsx 字节（首行表头，消息平铺，序号跨群连续递增）。

    每个群日记录的 messages_json 逐条展开为一行：
    群名称、采集日期在记录行上，消息字段（发送人/类型/内容/时间）取自消息体。

    :param rows: 当日全部 ChatRecordDay 行，调用方保证按 roomid 升序
    :type rows: List[ChatRecordDay]
    :return: xlsx 文件字节
    :rtype: bytes
    """
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "群聊记录"
    sheet.append(_HEADERS)
    for cell in sheet[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")

    seq = 0
    for record in rows:
        # roomid 字段非空，room_name 可能为空；为空取 roomid，仍为空填 '-'
        room_name = record.room_name or record.roomid or "-"
        # collect_date 为 date 对象，isoformat 即 yyyy-MM-dd
        collect_date = record.collect_date.isoformat()
        for message in record.messages_json or []:
            seq += 1
            row = [
                seq,
                room_name,
                collect_date,
                _format_sender_name(message),
                _format_sender_type(message.get("sender_type")),
                _format_content(message),
                _format_msgtime(message.get("msgtime")),
            ]
            # 写入前统一剔除字符串中的非法 XML 控制字符（如 \x0b 垂直制表符），避免 openpyxl 抛 IllegalCharacterError
            sheet.append([_sanitize_excel(v) if isinstance(v, str) else v for v in row])

    # 列宽
    for idx, width in enumerate(_COLUMN_WIDTHS, 1):
        sheet.column_dimensions[sheet.cell(row=1, column=idx).column_letter].width = width

    buf = BytesIO()
    workbook.save(buf)
    return buf.getvalue()


async def export_chat_records(db: AsyncSession, collect_date: str) -> Tuple[str, str]:
    """
    导出指定采集日期全部群全部消息为 xlsx，返回 (filename, content_base64)。

    collect_date 为空串时默认前一天（复刻 list_groups 语义）。

    :param db: DB session
    :type db: AsyncSession
    :param collect_date: 采集日期 ISO 字符串，空串默认前一天
    :type collect_date: str
    :return: (文件名, xlsx 字节 base64)
    :rtype: Tuple[str, str]
    """
    if not collect_date:
        collect_date = (date.today() - timedelta(days=1)).isoformat()

    rows = await ChatRecordRepository(db).list_all_by_date(collect_date)
    xlsx_bytes = build_chat_record_xlsx(rows)
    filename = f"chat_records_{collect_date}.xlsx"
    content_base64 = base64.b64encode(xlsx_bytes).decode("ascii")
    return filename, content_base64
