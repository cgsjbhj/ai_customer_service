#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_record.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 群聊记录模块 Pydantic Schema (请求/响应)

from typing import List, Optional

from pydantic import Field

from app.schemas.common import CSTBaseModel

# ── 消息单项 ────────────────────────────────────────────


class ChatMessageItem(CSTBaseModel):
    """messages_json 中的单条消息"""

    msgid: str
    from_user: str
    from_user_name: Optional[str] = None
    msgtype: str
    content: Optional[str] = None
    sdkfileid: Optional[str] = None
    msgtime: str
    sender_type: int
    image_url: Optional[str] = None
    file_record_id: Optional[int] = None


# ── 请求体 ──────────────────────────────────────────────


class ChatRecordExportRequest(CSTBaseModel):
    """群聊记录 Excel 导出请求"""

    collect_date: str = Field(default="", description="采集日期 ISO 字符串，空串默认前一天")


# ── page_size 可选值 ──────────────────────────────────
ALLOWED_PAGE_SIZES = [10, 20, 50, 100]


class ListGroupsRequest(CSTBaseModel):
    """群聊列表查询请求"""

    collect_date: Optional[str] = None
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, description="每页条数")


class ListMessagesRequest(CSTBaseModel):
    """群聊消息查询请求"""

    collect_date: str
    roomid: str
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=50, ge=1, description="每页条数")


# ── 响应体 ──────────────────────────────────────────────


class ChatRecordGroupItem(CSTBaseModel):
    """某天某个群的摘要信息"""

    roomid: str
    room_name: Optional[str] = None
    message_count: int
    collect_date: str


class ListMessagesResponse(CSTBaseModel):
    """群聊消息详情响应"""

    roomid: str
    room_name: Optional[str] = None
    collect_date: str
    message_count: int
    messages: List[ChatMessageItem]
    page: int
    page_size: int


class ChatRecordExportResponse(CSTBaseModel):
    """群聊记录 Excel 导出响应（xlsx 字节 base64 编码，前端解码为 Blob 下载）"""

    filename: str
    content_base64: str
