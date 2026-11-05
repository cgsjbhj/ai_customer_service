#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: schemas.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 LLM 结构化输出契约（意图分类 + 需求清单/诉求内容/服务效果/产品问题 4 维分析）

from typing import List, Literal, Optional

from pydantic import Field

from app.schemas.common import CSTBaseModel


# ── 通用证据条目基类 ──────────────────────────────────
class _EvidenceBase(CSTBaseModel):
    """带证据 message_id 的条目基类。"""

    evidence_message_ids: List[str] = Field(default_factory=list)


# ── 0. 消息意图分类（收尾话术过滤）─────────────────────
class MessageIntentItem(CSTBaseModel):
    """单条客户消息的意图分类（不输出 reason：排除逻辑只用 intent，省输出 token）。"""

    msgid: str
    intent: Literal["consultation", "acknowledgment", "noise"]


class IntentClassificationResult(CSTBaseModel):
    """消息意图分类输出。"""

    items: List[MessageIntentItem] = Field(default_factory=list)


# ── 1. 需求分析清单 ───────────────────────────────────
class RequirementCustomerRef(CSTBaseModel):
    """需求项来源客户引用（由后端从证据消息反查回填，不信任 LLM 预填值）。"""

    customer_wx_user_id: Optional[str] = None
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None


class RequirementItem(_EvidenceBase):
    """可排期需求项。"""

    issue_summary: str  # 客户问题汇总（多条原话聚合，≤120 字）
    requirement: str  # 提炼需求（可排期改进表述，≤80 字）
    priority: str = "P3"  # P1/P2/P3
    module: str = ""  # 业务模块标签（订单/采购/分拣/财务/商品/进销存/供应链/打印/系统稳定性…自由归类）
    group: str = "待定"  # 负责组（注入部门枚举；无法判断归「待定」）
    # 来源客户（后端从证据消息反查回填）
    customers: List[RequirementCustomerRef] = Field(default_factory=list)


class RequirementAnalysisResult(CSTBaseModel):
    """需求分析清单 LLM 输出（分组与统计由服务端计算）。"""

    items: List[RequirementItem] = Field(default_factory=list)


# ── 1b. 诉求内容分析（2026-09 恢复，与需求清单并存）─────────
class DemandTopic(_EvidenceBase):
    """主题聚类项。"""

    topic: str
    count: int = 0
    sample_question: Optional[str] = None


class DemandItem(_EvidenceBase):
    """分类诉求项。"""

    category: str  # consultation/feedback/complaint/suggestion/order/irrelevant
    title: str
    detail: str = ""
    # 来源群与客户（后端从证据消息反查回填，不信任 LLM 预填值）
    customer_wx_user_id: Optional[str] = None
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None


class DemandQuestion(_EvidenceBase):
    """高频问题项（question/count 缺一不可，否则查询端按空壳条目过滤）。"""

    question: str
    count: int = 0


class DemandAnalysisResult(CSTBaseModel):
    """诉求内容分析输出（topics/demands/top_questions）。"""

    topics: List[DemandTopic] = Field(default_factory=list)
    demands: List[DemandItem] = Field(default_factory=list)
    top_questions: List[DemandQuestion] = Field(default_factory=list)


# ── 2. 服务效果分析 ────────────────────────────────────
class ServiceQualityIssue(_EvidenceBase):
    """服务效果问题项。"""

    category: str  # unresolved / repeat_question / vague_answer / shirk / knowledge_gap / slow_handling
    description: str
    staff_name: Optional[str] = None


class ServiceQualityResult(CSTBaseModel):
    """服务效果分析输出。"""

    resolution_rate: Optional[float] = None  # 估算的一次性解决率（0-1）
    closed_loop_count: int = 0
    unresolved_count: int = 0
    issues: List[ServiceQualityIssue] = Field(default_factory=list)
    script_shortcomings: List[str] = Field(default_factory=list)  # 话术短板


# ── 4. 产品 / 活动问题 ─────────────────────────────────
class ProductIssue(_EvidenceBase):
    """产品/活动问题项。"""

    kind: str  # product_pain / activity_bug / copy_ambiguity / feature_gap
    title: str
    detail: str = ""
    severity: str = "medium"  # low / medium / high
    # 来源群与客户（后端从证据消息反查回填，不信任 LLM 预填值）
    customer_wx_user_id: Optional[str] = None
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None


class ProductIssuesResult(CSTBaseModel):
    """产品/活动问题输出。"""

    items: List[ProductIssue] = Field(default_factory=list)


# ── 5. 实施纪要五段式点评（spec: report-minutes；date 级批量，失败降级）─────────
class MinutesCommentItem(CSTBaseModel):
    """单条纪要的五段式点评。"""

    msgid: str = Field(..., description="来源消息 ID，原样返回输入编号")
    problem_solution: str = Field(default="", description="问题/方案：本条纪要反映的问题与给出的方案要点")
    today_work: str = Field(default="", description="当日工作：当日实际完成事项的概括")
    boss_view: str = Field(default="", description="老板视角：客户老板/决策者关心什么、态度如何")
    anomaly: str = Field(default="", description="异常：风险点、异常信号或需上级关注的事项")
    tip: str = Field(default="", description="提示：给实施/CSM 的下一步行动建议")


class MinutesCommentResult(CSTBaseModel):
    """纪要点评批量输出（单 chunk 一份，跨 chunk 合并）。"""

    items: List[MinutesCommentItem] = Field(default_factory=list)


# ── 合并批输出（两批，共用同一份 transcript 切块）─────────
class CustomerViewBatchResult(CSTBaseModel):
    """客户视角批：需求分析清单 + 诉求内容分析，单次调用合并输出。"""

    requirement: RequirementAnalysisResult = Field(default_factory=RequirementAnalysisResult)
    demand: DemandAnalysisResult = Field(default_factory=DemandAnalysisResult)


class IssueViewBatchResult(CSTBaseModel):
    """问题视角批：服务效果 + 产品/活动问题，单次调用合并输出。"""

    service_quality: ServiceQualityResult = Field(default_factory=ServiceQualityResult)
    product_issues: ProductIssuesResult = Field(default_factory=ProductIssuesResult)


class DayViewBatchResult(CSTBaseModel):
    """全维度合批（CHAT_ANALYSIS_MERGE_BATCHES=true）：四段单次调用合并输出，省 transcript 输入。"""

    requirement: RequirementAnalysisResult = Field(default_factory=RequirementAnalysisResult)
    demand: DemandAnalysisResult = Field(default_factory=DemandAnalysisResult)
    service_quality: ServiceQualityResult = Field(default_factory=ServiceQualityResult)
    product_issues: ProductIssuesResult = Field(default_factory=ProductIssuesResult)


# ── 兼容旧引用（consolidation）─────────────────────────
TopicCluster = DemandTopic
TopQuestion = DemandQuestion
