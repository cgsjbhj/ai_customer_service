#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversation.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 对话模块 Pydantic Schema (请求/响应)

from typing import List, Optional

from app.schemas.common import CSTBaseModel

# ── 请求体 ────────────────────────────────────────────────

class AgentListRequest(CSTBaseModel):
    """Agent 列表请求 (保留扩展)"""
    pass


class ListConversationsRequest(CSTBaseModel):
    """会话列表请求"""
    limit: int = 10
    agent_id: Optional[str] = None


class CreateConversationRequest(CSTBaseModel):
    """创建会话请求"""
    session_id: str
    agent_id: Optional[str] = None


class ListMessagesRequest(CSTBaseModel):
    """消息历史请求"""
    session_id: str
    agent_id: Optional[str] = None


class SendMessageRequest(CSTBaseModel):
    """发送消息请求"""
    session_id: str
    agent_id: Optional[str] = None
    content: str
    type: str = "text"


class PollMessagesRequest(CSTBaseModel):
    """
    消息轮询请求
    :ivar session_id: 会话 ID
    :ivar after_seq_id: 仅返回 answer_seq_id 大于此值的消息 (客户端上次已读最大 seq)
    """

    session_id: str
    after_seq_id: int = 0


class DeleteConversationRequest(CSTBaseModel):
    """删除会话请求"""
    session_id: str


# ── 响应体 ────────────────────────────────────────────────

class AgentPublic(CSTBaseModel):
    """Agent 公开信息"""
    id: str
    name: str
    icon: Optional[str] = None
    description: Optional[str] = None


class MessagePair(CSTBaseModel):
    """
    消息对: 一次问答 = 用户提问 + LLM 回答
    :ivar question_seq_id: 提问序号 (会话内自增, Redis INCR)
    :ivar question: 用户提问内容
    :ivar question_at: 提问发送时间 (毫秒级时间戳)
    :ivar answer_seq_id: 回答序号 (会话内自增, Redis INCR)
    :ivar answer: LLM 回答内容
    :ivar answer_at: LLM 回答时间 (毫秒级时间戳)
    :ivar duration_ms: LLM 回答耗时 (毫秒)
    """
    question_seq_id: int
    question: str
    question_at: int
    answer_seq_id: int
    answer: str
    answer_at: int
    duration_ms: int


class ConversationPublic(CSTBaseModel):
    """会话公开信息"""
    id: int
    session_id: str
    agent_id: Optional[str] = None
    title: str = "新对话"
    preview: str = ""
    updated_at: str  # ISO 格式兼容前端
    message_count: int = 0
    messages: List[MessagePair] = []
