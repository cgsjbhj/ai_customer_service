#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告查询 API 的请求/响应契约（双轨员工时效 + 纯时长超时 + 模块状态）

from typing import Dict, List, Optional

from pydantic import Field

from app.schemas.common import CSTBaseModel


class ReportDateRequest(CSTBaseModel):
    """按日期+时段查询报告的请求。"""

    report_date: str = Field(..., description="报告日期 ISO 字符串")
    time_slot: str = Field(default="day", description="时段 day/evening/night")


class OverviewRequest(ReportDateRequest):
    """一览图请求。"""


class ModuleStatusRequest(ReportDateRequest):
    """模块状态信号请求（供前端按需加载决策）。"""


# ── 员工时效：独占轨 ─────────────────────────────────
class StaffTimelinessItem(CSTBaseModel):
    """独占轨员工个人时效（回复量=去重群数；发送消息量=时段全量消息）。"""

    staff_id: Optional[int] = None
    staff_name: Optional[str] = None
    responder_wx_user_id: Optional[str] = None
    department_id: Optional[int] = None
    replied_room_count: int = 0
    message_count: int = 0
    avg_reply_seconds: float = 0
    median_reply_seconds: Optional[float] = None
    p90_reply_seconds: Optional[float] = None
    reply_time_buckets: Dict[str, int] = Field(
        default_factory=dict,
        description="细分回复时长分桶计数 0-5/5-10/10-15/15-30/30+ 分钟",
    )
    timeout_count: int = 0
    timeout_rate: float = 0.0
    miss_count: int = 0


class DepartmentTimelinessGroup(CSTBaseModel):
    """独占轨按部门分组。"""

    department_id: int
    department_name: str
    staffs: List[StaffTimelinessItem]


class ExclusiveCoverage(CSTBaseModel):
    """独占轨覆盖摘要。"""

    total_event_count: int = 0
    answered_count: int = 0
    miss_count: int = 0
    bot_event_count: int = 0
    unmatched_staff_event_count: int = 0


class ExclusiveTrack(CSTBaseModel):
    """独占轨（单人单群，个人归责）。"""

    coverage: ExclusiveCoverage = ExclusiveCoverage()
    departments: List[DepartmentTimelinessGroup] = []
    unassigned_department_staffs: List[StaffTimelinessItem] = []


# ── 员工时效：共享轨 ─────────────────────────────────
class SharedIndividualContrib(CSTBaseModel):
    """共享轨个人首响贡献。"""

    staff_id: Optional[int] = None
    staff_name: Optional[str] = None
    responder_wx_user_id: Optional[str] = None
    replied_room_count: int = 0
    first_response_count: int = 0
    message_count: int = 0
    avg_reply_seconds: float = 0
    median_reply_seconds: Optional[float] = None
    p90_reply_seconds: Optional[float] = None
    reply_time_buckets: Dict[str, int] = Field(
        default_factory=dict,
        description="细分回复时长分桶计数 0-5/5-10/10-15/15-30/30+ 分钟",
    )
    timeout_count: int = 0
    timeout_rate: float = 0.0


class SharedTeam(CSTBaseModel):
    """共享轨团队级 KPI。"""

    first_response_p50_seconds: float = 0
    first_response_p90_seconds: float = 0
    team_miss_count: int = 0
    team_miss_rate: float = 0.0


class SharedCoverage(CSTBaseModel):
    """共享轨覆盖摘要。"""

    total_event_count: int = 0
    individual_contrib_count: int = 0
    team_miss_count: int = 0
    bot_event_count: int = 0
    unmatched_staff_event_count: int = 0


class SharedTrack(CSTBaseModel):
    """共享轨（多人多群，首响归属 + 团队漏接）。"""

    coverage: SharedCoverage = SharedCoverage()
    team: SharedTeam = SharedTeam()
    individual_contrib: List[SharedIndividualContrib] = []


class UnmatchedResponder(CSTBaseModel):
    """未绑定群的人工回复人（待维护绑定/员工主数据）。"""

    responder_wx_user_id: str
    replied_room_count: int = 0
    reply_count: int = 0
    message_count: int = 0


class StaffTimelinessRequest(ReportDateRequest):
    """员工时效请求（支持按负责模式过滤）。"""

    mode: Optional[str] = Field(
        default=None,
        pattern="^(exclusive|shared|all)$",
        description="exclusive/shared/all，默认 all",
    )


class StaffTimelinessResponse(CSTBaseModel):
    """员工时效完整响应（独占 / 共享双轨 + 未匹配回复人）。"""

    exclusive: ExclusiveTrack
    shared: SharedTrack
    unmatched_responders: List[UnmatchedResponder]


# ── 客户咨询量 ────────────────────────────────────────
class CustomerVolumeRequest(ReportDateRequest):
    """客户咨询量请求。"""

    top_n: Optional[int] = Field(default=None, ge=1, le=100, description="TOP N")


# ── 超时会话清单 ──────────────────────────────────────
class TimeoutConversationsRequest(ReportDateRequest):
    """超时会话清单请求（纯时长口径：is_timeout 或 未回复）。"""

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
    responsibility_mode: Optional[str] = None
    is_timeout: Optional[bool] = None


class TimeoutConversationsResponse(CSTBaseModel):
    """超时会话清单分页数据。"""

    items: List[TimeoutConversationItem]
    page: int
    page_size: int
    total: int


class TimeoutConversationExportRequest(ReportDateRequest):
    """超时会话 Excel 导出请求。"""


class TimeoutConversationExportResponse(CSTBaseModel):
    """超时会话 Excel 导出响应（xlsx 字节 base64 编码，前端解码为 Blob 下载）。"""

    filename: str
    content_base64: str


# ── 月报超时会话清单（仅白天 09:00-18:30 时段）──────────────────
class MonthlyTimeoutConversationsRequest(CSTBaseModel):
    """月报超时会话清单请求（report_month=YYYY-MM；口径同日报，仅 day 槽）。"""

    report_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="报告月份 YYYY-MM")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class MonthlyTimeoutExportRequest(CSTBaseModel):
    """月报超时会话 Excel 导出请求。"""

    report_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="报告月份 YYYY-MM")


# ── 模块状态信号 ──────────────────────────────────────
class ModuleStatusResponse(CSTBaseModel):
    """各报告模块是否有非空数据（供前端按需加载）。"""

    overview: bool = False
    behavior: bool = False
    staff_timeliness: bool = False
    customer_volume: bool = False
    demand: bool = False
    service_quality: bool = False
    product_issues: bool = False
    timeout: bool = False


# ── 员工群回复统计（全群口径，不区分绑定关系） ─────────────
class GroupReplyStatsRequest(ReportDateRequest):
    """员工群回复统计请求。"""


class GroupReplyStatsItem(CSTBaseModel):
    """员工群回复统计单项：回复量(群)=去重回复群数，发送消息总数=时段内员工消息量；
    部门字段为生成时刻快照（未匹配员工为空，历史数据缺字段同样落默认值）。"""

    responder_wx_user_id: str
    staff_name: str = "-"
    department_id: Optional[int] = None
    department_name: str = ""
    replied_room_count: int = 0
    message_count: int = 0


class GroupReplyStatsResponse(CSTBaseModel):
    """员工群回复统计响应（按回复量(群)降序）。"""

    items: List[GroupReplyStatsItem] = []


# ── 报告分享（静态 HTML + COS + Redis token） ─────────────
class ReportShareRequest(ReportDateRequest):
    """报告分享签发/推送请求。"""


class ReportShareResponse(CSTBaseModel):
    """报告分享响应（COS 静态 HTML 访问链接）。"""

    share_url: str
    reused: bool = Field(default=False, description="是否复用既有未过期 token")
