#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conversation.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 对话模块 Pydantic Schema (请求/响应)

from typing import Any, List, Optional

from pydantic import field_validator

from app.schemas.common import CSTBaseModel

# ── 请求体 ────────────────────────────────────────────────


class AgentListRequest(CSTBaseModel):
    """Agent 列表请求 (保留扩展)"""

    pass


class ListConversationsRequest(CSTBaseModel):
    """会话列表请求"""

    limit: int = 10
    agent_id: Optional[str] = None


class ListMessagesRequest(CSTBaseModel):
    """消息历史请求"""

    session_id: str
    agent_id: Optional[str] = None


class SendMessageRequest(CSTBaseModel):
    """发送消息请求

    :ivar callback_url: webhook 回调 URL (外部系统异步取回答; 为空则消费者不回调)
    :ivar robotKey: webhook 模式 robotKey (存在时走 IP 白名单+匿名; 不存在时走 JWT)
    :ivar conversationId: 外部系统会话 ID (webhook 模式专用)
    :ivar contentType: 消息类型 1=文本 2=文本 7=图片 (webhook 模式专用)
    :ivar isGroupChat: 是否群聊 (webhook 模式专用)
    :ivar pic: 图片 URL (webhook 模式专用)
    :ivar messageId: 消息 ID (webhook 模式专用)
    :ivar senderName: 发送者名称 (webhook 模式专用)
    """

    session_id: str = ""
    agent_id: Optional[str] = None
    content: str = ""
    type: str = "text"
    callback_url: Optional[str] = None
    robotKey: Optional[str] = None
    conversationId: Optional[str] = None
    contentType: Optional[int] = None
    isGroupChat: Optional[bool] = None
    pic: Optional[str] = None
    messageId: Optional[str] = None
    senderName: Optional[str] = None
    senderId: Optional[str] = None

    @field_validator("messageId", "conversationId", "senderId", mode="before")
    @classmethod
    def _str_id_coerce(cls, v: Any) -> Any:
        """
        有机云 ID 类字段 (messageId/conversationId/senderId) 可能以 int 形式上送,
        Pydantic v2 不做 int→str 自动转换, 入口统一归一化为 str
        (非 2xx 会诱发外部平台重推, 422 必须避免)

        :param v: 原始字段值
        :type v: Any
        :return: int 归一化为 str 后的值, 其余原样返回
        :rtype: Any
        """
        if isinstance(v, int) and not isinstance(v, bool):
            return str(v)
        return v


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
