#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告查询 API 的请求/响应契约

from typing import Dict, List, Optional

from pydantic import Field

from app.schemas.common import CSTBaseModel


class ReportDateRequest(CSTBaseModel):
    """按日期+时段查询报告的请求。"""

    report_date: str = Field(..., description="报告日期 ISO 字符串")
    time_slot: str = Field(default="day", description="时段 day/evening")


class OverviewRequest(ReportDateRequest):
    """一览图请求。"""


class StaffTimelinessRequest(ReportDateRequest):
    """员工时效请求。"""

    department_id: Optional[int] = Field(default=None, description="按部门过滤")


class StaffTimelinessBuckets(CSTBaseModel):
    """员工时效固定分桶。"""

    under_1: int = 0
    one_to_five: int = Field(default=0, alias="1_5")
    five_to_fifteen: int = Field(default=0, alias="5_15")
    fifteen_to_thirty: int = Field(default=0, alias="15_30")
    over_30: int = 0
    unanswered: int = 0


class StaffTimelinessItem(CSTBaseModel):
    """员工或未匹配回复人的时效分桶。"""

    staff_id: Optional[int] = None
    staff_name: Optional[str] = None
    responder_wx_user_id: Optional[str] = None
    buckets: Dict[str, int]
    reply_count: int = 0
    message_count: int = 0


class DepartmentTimelinessGroup(CSTBaseModel):
    """已分配部门的员工时效分组。"""

    department_id: int
    department_name: str
    staffs: List[StaffTimelinessItem]


class StaffTimelinessCoverage(CSTBaseModel):
    """员工时效统计覆盖摘要。"""

    total_event_count: int
    assigned_staff_event_count: int
    unmatched_staff_event_count: int
    bot_event_count: int
    unanswered_event_count: int


class StaffTimelinessResponse(CSTBaseModel):
    """员工时效完整响应。"""

    coverage: StaffTimelinessCoverage
    departments: List[DepartmentTimelinessGroup]
    unassigned_department_staffs: List[StaffTimelinessItem]
    unmatched_responders: List[StaffTimelinessItem]


class CustomerVolumeRequest(ReportDateRequest):
    """客户咨询量请求。"""

    top_n: Optional[int] = Field(default=None, ge=1, le=100, description="TOP N")


class TimeoutConversationsRequest(ReportDateRequest):
    """超时会话清单请求。"""

    bucket_filter: Optional[List[str]] = Field(default=None, description="桶过滤，默认 15_30/over_30/unanswered")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class TimeoutConversationItem(CSTBaseModel):
    """超时会话清单单项。"""

    id: int
    report_date: str
    roomid: str
    room_name: Optional[str] = None
    customer_wx_user_id: str
    customer_name: Optional[str] = None
    question_msgid: str
    question_msgtime: int
    question_content: Optional[str] = None
    reply_msgid: Optional[str] = None
    reply_msgtime: Optional[int] = None
    reply_duration_seconds: Optional[int] = None
    responder_type: Optional[int] = None
    staff_id: Optional[int] = None
    staff_name: Optional[str] = None
    department_id: Optional[int] = None
    bucket: str


class TimeoutConversationsResponse(CSTBaseModel):
    """超时会话清单分页数据。"""

    items: List[TimeoutConversationItem]
    page: int
    page_size: int
    total: int


class TimeoutConversationExportRequest(ReportDateRequest):
    """超时会话 Excel 导出请求。"""

    bucket_filter: Optional[List[str]] = Field(default=None, description="桶过滤，默认 15_30/over_30/unanswered")


class TimeoutConversationExportResponse(CSTBaseModel):
    """超时会话 Excel 导出响应（xlsx 字节 base64 编码，前端解码为 Blob 下载）。"""

    filename: str
    content_base64: str
