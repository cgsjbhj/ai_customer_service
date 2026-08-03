#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: group_daily_chat_summary.py
# @Author: 金松
# @Date: 2026/7/29
# @Desc: 群日聊天运营摘要请求、响应和内部结构化输出契约

from datetime import datetime
from typing import List, Optional

from pydantic import Field

from app.schemas.chat_record import ALLOWED_PAGE_SIZES, ChatMessageItem
from app.schemas.common import CSTBaseModel


class EvidenceItem(CSTBaseModel):
    """由真实消息重建的证据。"""

    msgid: str
    from_user: str
    from_user_name: Optional[str] = None
    msgtype: str
    content: Optional[str] = None
    msgtime: str
    sender_type: int


class CustomerIssue(CSTBaseModel):
    """客户诉求或问题。"""

    title: str
    detail: str
    priority: str
    evidence_message_ids: List[str] = Field(default_factory=list)


class ServiceAction(CSTBaseModel):
    """客服处理动作。"""

    action: str
    outcome: str
    evidence_message_ids: List[str] = Field(default_factory=list)


class FollowUp(CSTBaseModel):
    """待跟进事项。"""

    item: str
    priority: str
    evidence_message_ids: List[str] = Field(default_factory=list)


class Risk(CSTBaseModel):
    """风险项。"""

    description: str
    level: str
    evidence_message_ids: List[str] = Field(default_factory=list)


class GroupDailyChatSummaryContent(CSTBaseModel):
    """LLM 返回并持久化的固定摘要结构。"""

    overview: str = ""
    customer_issues: List[CustomerIssue] = Field(default_factory=list)
    service_actions: List[ServiceAction] = Field(default_factory=list)
    follow_ups: List[FollowUp] = Field(default_factory=list)
    risks: List[Risk] = Field(default_factory=list)


class ListSummariesRequest(CSTBaseModel):
    """摘要分页列表请求。"""

    collect_date: Optional[str] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20)

    def valid_page_size(self) -> bool:
        """
        判断页大小是否符合项目分页枚举。
        :return: 是否有效
        :rtype: bool
        """
        return self.page_size in ALLOWED_PAGE_SIZES


class SummaryDetailRequest(CSTBaseModel):
    """摘要详情请求。"""

    collect_date: str
    roomid: str


class SummaryListItem(CSTBaseModel):
    """摘要列表单项。"""

    collect_date: str
    roomid: str
    room_name: Optional[str] = None
    source_message_count: int
    overview: str
    status: str
    highest_risk_level: Optional[str] = None
    generated_at: Optional[datetime] = None


class SummaryListResponse(CSTBaseModel):
    """摘要分页数据。"""

    items: List[SummaryListItem]
    page: int
    page_size: int
    total: int


class SummaryDetailResponse(CSTBaseModel):
    """摘要详情及证据。"""

    collect_date: str
    roomid: str
    room_name: Optional[str] = None
    source_message_count: int
    generated_at: Optional[datetime] = None
    summary: GroupDailyChatSummaryContent
    evidence: List[EvidenceItem]
