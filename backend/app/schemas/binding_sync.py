#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_sync.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定自动维护契约 — 变更提案列表/决策 + 规则集读写 + 模式与状态

from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProposalListRequest(BaseModel):
    """提案列表请求。"""

    status: Optional[str] = Field(default="pending", description="状态过滤 pending/approved/rejected/空=全部")
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数")


class ProposalItem(BaseModel):
    """提案条目。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    roomid: str
    old_room_name: Optional[str] = None
    new_room_name: Optional[str] = None
    current_binding: str = Field(description="当前绑定 wx 列表 JSON")
    inferred_binding: str = Field(description="推断绑定 wx 列表 JSON")
    rule_desc: str
    source: str
    status: str
    decided_by: Optional[str] = None


class ProposalListResponse(BaseModel):
    """提案列表响应。"""

    items: List[ProposalItem]
    page: int
    page_size: int
    total: int


class ProposalDecideRequest(BaseModel):
    """提案决策请求。"""

    id: int = Field(description="提案 ID")
    action: str = Field(description="approve | reject")


class BindingRule(BaseModel):
    """一条推断规则。"""

    type: str = Field(description="prefix | code | contains")
    pattern: str = Field(description="匹配模式（前缀串/代号/包含子串）")
    staff: List[str] = Field(description="负责人 wx_user_id 集合（1..n 人）")


class BindingRulesResponse(BaseModel):
    """规则集响应。"""

    rules: List[Any] = Field(description="生效规则集（未配置返回内置默认）")
    is_default: bool = Field(description="是否为内置默认集")


class BindingRulesSaveRequest(BaseModel):
    """规则集保存请求。"""

    rules: List[BindingRule] = Field(description="完整规则集（整体替换）")


class ModeSaveRequest(BaseModel):
    """模式保存请求。"""

    mode: str = Field(description="off | review | auto")


class BindingSyncStatusResponse(BaseModel):
    """绑定维护状态。"""

    mode: str
    pending_count: int
    is_default_rules: bool
