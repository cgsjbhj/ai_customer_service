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
class TimeoutFilterFields(CSTBaseModel):
    """超时会话清单筛选字段（日报/月报请求共用；服务端筛选）。"""

    keyword: Optional[str] = Field(default=None, description="关键字：客户名/群名/问题内容模糊匹配")
    responder: Optional[str] = Field(default=None, description="回复人（员工名，精确匹配）")
    status: Optional[str] = Field(
        default=None,
        pattern="^(timeout|unanswered)$",
        description="状态筛选：timeout=仅超时 / unanswered=仅未回复，缺省全部",
    )


class TimeoutConversationsRequest(ReportDateRequest, TimeoutFilterFields):
    """超时会话清单请求（纯时长口径：is_timeout 或 未回复；支持服务端筛选+分页）。"""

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


# ── 月报超时会话清单（仅白天 09:00-18:30 时段）──────────────────
class MonthlyTimeoutConversationsRequest(TimeoutFilterFields):
    """月报超时会话清单请求（report_month=YYYY-MM；口径同日报，仅 day 槽；支持服务端筛选+分页）。"""

    report_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="报告月份 YYYY-MM")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


# ── 模块状态信号 ──────────────────────────────────────
class ModuleStatusResponse(CSTBaseModel):
    """各报告模块是否有非空数据（供前端按需加载）。"""

    overview: bool = False
    behavior: bool = False
    staff_timeliness: bool = False
    customer_volume: bool = False
    requirement: bool = False
    demand: bool = False
    service_quality: bool = False
    product_issues: bool = False
    timeout: bool = False
    minutes: bool = False


# ── 需求分析清单（LLM 提炼，按部门组归类）──────────────────
class RequirementCustomerItem(CSTBaseModel):
    """需求项来源客户（可追溯跳转超时会话清单）。"""

    customer_wx_user_id: Optional[str] = None
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None


class RequirementItemOut(CSTBaseModel):
    """需求清单单项。"""

    issue_summary: str = ""
    requirement: str = ""
    priority: str = "P3"
    module: str = ""
    customers: List[RequirementCustomerItem] = []
    evidence_message_ids: List[str] = []


class RequirementGroupOut(CSTBaseModel):
    """需求清单分组（部门组）。"""

    group_name: str
    items: List[RequirementItemOut] = []


class RequirementSummary(CSTBaseModel):
    """需求清单统计摘要（服务端计算，不信任 LLM 自报数）。"""

    group_count: int = 0
    item_count: int = 0
    p1_count: int = 0
    customer_count: int = 0


class RequirementListResponse(CSTBaseModel):
    """需求分析清单响应。"""

    groups: List[RequirementGroupOut] = []
    summary: RequirementSummary = RequirementSummary()


# ── 诉求内容分析（2026-09 恢复，按群负责人所属组别分组）────────
# 诉求分类六类枚举的展示标签（导出列与前端展示共用口径）
DEMAND_CATEGORY_LABELS: Dict[str, str] = {
    "consultation": "咨询",
    "feedback": "反馈",
    "complaint": "投诉",
    "suggestion": "建议",
    "order": "订单成交",
    "irrelevant": "无关",
}


def demand_category_label(category: str) -> str:
    """
    诉求分类码转中文标签（未知分类码原样返回，历史脏数据兜底）。

    :param category: 诉求分类码（六类枚举之一）
    :type category: str
    :return: 中文标签或原值
    :rtype: str
    """
    return DEMAND_CATEGORY_LABELS.get(category, category)


class DemandItemOut(CSTBaseModel):
    """分类诉求单项（含来源客户与组别归属）。"""

    category: str = ""
    category_label: str = ""
    title: str = ""
    detail: str = ""
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None
    owner_group: str = ""
    evidence_message_ids: List[str] = []


class DemandGroupOut(CSTBaseModel):
    """诉求清单分组（群负责人所属部门；未绑定置底）。"""

    group_name: str
    items: List[DemandItemOut] = []


class DemandSummary(CSTBaseModel):
    """诉求内容分析统计摘要（服务端计算）。"""

    group_count: int = 0
    item_count: int = 0
    category_counts: Dict[str, int] = {}
    unbound_count: int = 0


class DemandTopicOut(CSTBaseModel):
    """主题分布单项。"""

    topic: str = ""
    count: int = 0
    sample_question: Optional[str] = None


class DemandQuestionOut(CSTBaseModel):
    """高频问题单项。"""

    question: str = ""
    count: int = 0


class DemandListResponse(CSTBaseModel):
    """诉求内容分析响应（组别分组 + 辅助摘要）。"""

    groups: List[DemandGroupOut] = []
    topics: List[DemandTopicOut] = []
    top_questions: List[DemandQuestionOut] = []
    summary: DemandSummary = DemandSummary()


# ── 实施/回访纪要（spec: report-minutes-sections）──────────────────
class MinutesZeroSubmissionItem(CSTBaseModel):
    """零纪要成员清单单项（按实施组核对当日提交情况）。"""

    group_id: int = 0
    group_name: str = ""
    staff_name: str = ""
    wx_user_id: str = ""


class MinutesStats(CSTBaseModel):
    """纪要栏目统计（指标卡四项）。"""

    impl_count: int = 0
    visit_count: int = 0
    member_count: int = 0
    zero_submission_members: List[MinutesZeroSubmissionItem] = []


class MinutesComment(CSTBaseModel):
    """单条纪要的 LLM 五段式点评（月报条目无点评）。"""

    problem_solution: str = ""
    today_work: str = ""
    boss_view: str = ""
    anomaly: str = ""
    tip: str = ""


class MinutesItemOut(CSTBaseModel):
    """单条纪要条目（分节逐字摘录 + 来源元数据 + 点评）。"""

    type: str = ""
    type_label: str = ""
    source: str = ""
    base_info: str = ""
    today_work: str = ""
    issues: str = ""
    tomorrow_plan: str = ""
    comment: Optional[MinutesComment] = None
    room_name: str = ""
    msgtime: int = 0
    staff_name: str = "-"
    dedup: bool = False


class MinutesMemberOut(CSTBaseModel):
    """组内成员条目集合。"""

    staff_name: str = "-"
    wx_user_id: str = ""
    items: List[MinutesItemOut] = []


class MinutesGroupOut(CSTBaseModel):
    """实施组分块（一人多组时各组各一份）。"""

    group_id: int = 0
    group_name: str = ""
    members: List[MinutesMemberOut] = []


class MinutesRequest(ReportDateRequest):
    """纪要栏目请求（日报 day 槽承载当日条目；月报 report_date=月末 + time_slot=month 为整月条目）。"""


class MinutesResponse(CSTBaseModel):
    """实施/回访纪要栏目响应（指标卡统计 + 按实施组分块卡片流）。"""

    stats: MinutesStats = MinutesStats()
    groups: List[MinutesGroupOut] = []


# ── 统一栏目导出 ──────────────────────────────────────
EXPORT_MODULES = (
    "all",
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

# 月报支持的栏目子集（无 LLM 栏目；纪要为纯算法解析条目，月报同样支持）
MONTHLY_EXPORT_MODULES = (
    "all",
    "overview",
    "staff-timeliness",
    "group-reply-stats",
    "timeout",
    "behavior",
    "customer-volume",
    "minutes",
)


class ReportExportRequest(CSTBaseModel):
    """统一栏目导出请求：module 指定栏目（all=多 sheet 全量）；report_date/time_slot 与 report_month 二选一。"""

    report_date: Optional[str] = Field(default=None, description="报告日期 ISO 字符串（日报模式）")
    time_slot: str = Field(default="day", description="时段 day/evening/night（日报模式）")
    report_month: Optional[str] = Field(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="报告月份 YYYY-MM（月报模式）"
    )
    module: str = Field(default="all", description=f"栏目标识：{'/'.join(EXPORT_MODULES)}")
    # 超时清单筛选（服务端）
    keyword: Optional[str] = Field(default=None, description="超时清单：客户名/群名/问题内容关键字")
    responder: Optional[str] = Field(default=None, description="超时清单：回复人")
    status: Optional[str] = Field(default=None, pattern="^(timeout|unanswered)$", description="超时清单：状态筛选")
    # 需求清单筛选（与前端客户端筛选同口径）
    group: Optional[str] = Field(default=None, description="需求清单：部门组名")
    priority: Optional[str] = Field(default=None, pattern="^(P1|P2|P3)$", description="需求清单：优先级")
    biz_module: Optional[str] = Field(default=None, description="需求清单：业务模块")
    # 诉求内容分析筛选（与前端客户端筛选同口径）
    demand_group: Optional[str] = Field(default=None, description="诉求内容分析：组别（群负责人所属部门 / 未绑定）")
    demand_category: Optional[str] = Field(default=None, description="诉求内容分析：诉求分类码（六类枚举之一）")
    # LLM/统计栏目筛选（与前端客户端筛选同口径）
    category: Optional[str] = Field(default=None, description="服务效果/产品问题：类型筛选")
    department: Optional[str] = Field(default=None, description="员工时效/群回复统计：部门名")
    text: Optional[str] = Field(default=None, description="通用关键字搜索（客户/员工/群名/问题描述）")


class ReportExportResponse(CSTBaseModel):
    """统一导出响应（xlsx 字节 base64 编码，前端解码为 Blob 下载）。"""

    filename: str
    content_base64: str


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
