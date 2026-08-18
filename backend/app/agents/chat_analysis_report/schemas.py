#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: schemas.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 LLM 结构化输出契约（意图分类 + 6 维分析）

from typing import List, Optional

from pydantic import Field

from app.schemas.common import CSTBaseModel


# ── 通用证据条目基类 ──────────────────────────────────
class _EvidenceBase(CSTBaseModel):
    """带证据 message_id 的条目基类。"""

    evidence_message_ids: List[str] = Field(default_factory=list)


# ── 0. 消息意图分类（收尾话术过滤）─────────────────────
class MessageIntentItem(CSTBaseModel):
    """单条客户消息的意图分类。"""

    msgid: str
    intent: str  # consultation / acknowledgment / noise
    reason: str = ""


class IntentClassificationResult(CSTBaseModel):
    """消息意图分类输出。"""

    items: List[MessageIntentItem] = Field(default_factory=list)


# ── 1. 诉求内容分析 ────────────────────────────────────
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


class DemandAnalysisResult(CSTBaseModel):
    """诉求内容分析输出。"""

    topics: List[DemandTopic] = Field(default_factory=list)
    demands: List[DemandItem] = Field(default_factory=list)
    top_questions: List[_EvidenceBase] = Field(default_factory=list)


# ── 2. 客户情绪分析 ────────────────────────────────────
class SentimentItem(_EvidenceBase):
    """单条情绪事件。"""

    polarity: str  # positive / neutral / negative
    intensity: str = "low"  # low / medium / high（负面烈度）
    target_staff_name: Optional[str] = None
    target_wx_user_id: Optional[str] = None
    content: str = ""
    category: str = "neutral"  # compliment / criticism / complaint / recommendation
    # 发送人（客户）与群信息（LLM 输出标识，后端补名称），用于前端跳转聊天记录
    customer_wx_user_id: Optional[str] = None
    customer_name: Optional[str] = None
    roomid: Optional[str] = None
    room_name: Optional[str] = None


class SentimentSummary(CSTBaseModel):
    """情绪汇总统计。"""

    positive_count: int = 0
    neutral_count: int = 0
    negative_count: int = 0
    high_intensity_negative: int = 0


class SentimentAnalysisResult(CSTBaseModel):
    """客户情绪分析输出。"""

    summary: SentimentSummary = Field(default_factory=SentimentSummary)
    items: List[SentimentItem] = Field(default_factory=list)


# ── 3. 服务效果分析 ────────────────────────────────────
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


# ── 5. 社群风险分析 ────────────────────────────────────
class RiskEvent(_EvidenceBase):
    """风险事件项。"""

    kind: str  # advertisement / public_opinion / group_complaint / violation / competitor
    description: str
    severity: str = "medium"  # low / medium / high


class RiskAnalysisResult(CSTBaseModel):
    """社群风险分析输出。"""

    group_atmosphere: str = ""  # 群氛围描述
    items: List[RiskEvent] = Field(default_factory=list)


# ── 6. 客户分层画像 ────────────────────────────────────
class CustomerSegment(CSTBaseModel):
    """客户分层标签项。"""

    customer_wx_user_id: str
    customer_name: Optional[str] = None
    tag: str  # novice / veteran / picky / fan / bargain_hunter / regular
    reason: str = ""
    message_count: int = 0


class CustomerSegmentationResult(CSTBaseModel):
    """客户分层画像输出。"""

    items: List[CustomerSegment] = Field(default_factory=list)


# ── 7. 六维合并批输出（3+3 两批，共用同一份 transcript 切块）─────────
class CustomerViewBatchResult(CSTBaseModel):
    """客户视角批：诉求 + 情绪 + 客户分层，单次调用合并输出。"""

    demand: DemandAnalysisResult = Field(default_factory=DemandAnalysisResult)
    sentiment: SentimentAnalysisResult = Field(default_factory=SentimentAnalysisResult)
    segmentation: CustomerSegmentationResult = Field(default_factory=CustomerSegmentationResult)


class IssueViewBatchResult(CSTBaseModel):
    """问题视角批：服务效果 + 产品/活动问题 + 社群风险，单次调用合并输出。"""

    service_quality: ServiceQualityResult = Field(default_factory=ServiceQualityResult)
    product_issues: ProductIssuesResult = Field(default_factory=ProductIssuesResult)
    risk: RiskAnalysisResult = Field(default_factory=RiskAnalysisResult)


# ── 兼容旧引用（consolidation）─────────────────────────
TopicCluster = DemandTopic
TopQuestion = _EvidenceBase
