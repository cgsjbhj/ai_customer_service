#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 Pydantic 契约 (请求/响应)

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.schemas.common import CSTBaseModel

# QA 问答字段长度上限 (设计 D10: question ≤ 500 / answer ≤ 5000, 量级参照 TxtStrategy.max_answer_chars 放宽制定)
_QA_FIELD_LIMITS = {
    "question": 500,
    "answer": 5000,
}

# 定长字符串字段上限 (与模型 String(100) 列对齐, schema 层拦截避免裸 DB 异常 500)
_DB_VARCHAR_LIMITS = {
    "knowledge_base_id": 100,
    "business_module": 100,
}

# 校验字段中文名 (业务校验错误提示用)
_QA_FIELD_LABELS = {
    "question": "问题",
    "answer": "回答",
    "knowledge_base_id": "知识库 id",
    "business_module": "业务模块名",
}


def _ensure_varchar_limit(v: Any, field_name: str) -> Any:
    """
    定长字符串字段长度上限校验 (非 str 输入原样返回, 交给 pydantic 内建类型校验)
    以 mode="before" 接入: Field 的 max_length 约束先于默认 (after) validator 执行,
    超长会走 422 路径; before validator 抛 AppException 才能统一为业务码 1001,
    与 question/answer 的「超长」提示表现一致。

    :param v: 字段原始值 (可能非 str)
    :type v: Any
    :param field_name: 字段名 (用于取上限与错误提示)
    :type field_name: str
    :return: 原值
    :rtype: Any
    :raises AppException: 长度超过该字段上限
    """
    limit = _DB_VARCHAR_LIMITS.get(field_name)
    if isinstance(v, str) and limit is not None and len(v) > limit:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message=f"{_QA_FIELD_LABELS.get(field_name, field_name)}超长, 上限 {limit} 字符",
        )
    return v


# ── 导入响应 ──────────────────────────────────────────────


class ImportResult(BaseModel):
    """导入结果"""

    total: int = 0
    success: int = 0
    skipped: int = 0
    failed: int = 0
    errors: List[str] = []

    model_config = ConfigDict(from_attributes=True)


class ImportTaskResponse(BaseModel):
    """导入任务已发布的异步响应"""

    task_id: str = Field(..., description="异步任务标识")
    message: str = "文件已接收，后台处理中"


# ── 列表查询 ──────────────────────────────────────────────


class KnowledgeListRequest(BaseModel):
    """知识列表查询请求 (游标分页 + 多条件过滤)"""

    cursor: Optional[int] = Field(default=None, description="游标 id, 首次查询传 None")
    page_size: int = Field(default=20, ge=1, le=100, description="每页条数 (10/20/50/100)")
    uploader: Optional[str] = Field(default=None, description="上传人 (精确匹配)")
    business_module: Optional[str] = Field(default=None, description="业务模块名 (精确匹配)")
    status: Optional[int] = Field(default=None, description="状态: 0=禁用, 1=启用")
    keyword: Optional[str] = Field(default=None, description="原始文本关键字搜索 (模糊)")


class KnowledgeItem(CSTBaseModel):
    """知识列表单项"""

    id: int
    file_name: str
    line_number: int
    uploader: str
    upload_time: int
    last_modified_time: int
    upload_source: int
    file_type: str
    knowledge_base_id: str
    content_md5: str
    business_module: str
    status: int
    original_text: str
    answer: str
    question: str
    content_size: int
    recall_count: int
    hotness: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeListResponse(BaseModel):
    """知识列表响应"""

    items: List[KnowledgeItem] = []
    next_cursor: Optional[int] = Field(default=None, description="下一页游标, null 表示无更多数据")
    page_size: int = 20


# ── 手工新增 ──────────────────────────────────────────────


class KnowledgeCreateRequest(BaseModel):
    """手工新增单条 QA 知识请求 (设计 D2/D5/D10)"""

    question: str = Field(..., description="问题 (strip 后非空, ≤500 字符)")
    answer: str = Field(..., description="回答 (strip 后非空, ≤5000 字符)")
    knowledge_base_id: str = Field(..., max_length=100, description="知识库 id (strip 后非空, ≤100 字符)")
    business_module: str = Field(default="", max_length=100, description="业务模块名 (可选, 默认空串, ≤100 字符)")

    @field_validator("question", "answer", "knowledge_base_id", mode="before")
    @classmethod
    def _strip_and_check_required(cls, v: Any, info: ValidationInfo) -> Any:
        """
        必填字段 strip 归一化 + 非空 + 长度上限校验, 校验后回写 strip 值
        (service 层拿到的即为干净值, 无需二次 strip)

        空值/超长直接抛业务异常 AppException (code=1001) 而非 ValueError:
        pydantic 对非 ValueError 异常原样传播 (不转 422 ValidationError),
        由全局异常处理器转统一 {code, msg} 响应, 与知识库域其余业务校验错误表现一致。
        mode="before" 的原因: Field 的 max_length 约束先于默认 (after) validator 执行,
        超长会走 422 路径, before validator 才能把 knowledge_base_id 超长统一为业务码 1001。

        :param v: 字段原始值 (可能非 str, 交由 pydantic 内建类型校验)
        :type v: Any
        :param info: 校验上下文 (含字段名, 用于区分错误提示与长度上限)
        :type info: ValidationInfo
        :return: strip 归一化后的值 (非 str 输入原样返回)
        :rtype: Any
        :raises AppException: strip 后为空, 或超过该字段长度上限
        """
        if not isinstance(v, str):
            return v
        normalized = v.strip()
        if not normalized:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message=f"{_QA_FIELD_LABELS.get(info.field_name, info.field_name)}不能为空",
            )
        limit = _QA_FIELD_LIMITS.get(info.field_name)
        if limit is not None and len(normalized) > limit:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message=f"{_QA_FIELD_LABELS.get(info.field_name, info.field_name)}超长, 上限 {limit} 字符",
            )
        # 定长列字段 (knowledge_base_id, 模型 String(100)) 按 DB 列宽校验, 防裸 DB 异常
        return _ensure_varchar_limit(normalized, info.field_name)

    @field_validator("business_module", mode="before")
    @classmethod
    def _check_business_module_length(cls, v: Any, info: ValidationInfo) -> Any:
        """
        业务模块名长度上限校验 (按原始长度, 不 strip, 存储保持原样)

        :param v: 字段原始值 (可能非 str)
        :type v: Any
        :param info: 校验上下文 (含字段名)
        :type info: ValidationInfo
        :return: 原值
        :rtype: Any
        :raises AppException: 长度超过 100 字符
        """
        return _ensure_varchar_limit(v, info.field_name)


# ── 编辑 ──────────────────────────────────────────────────


class KnowledgeUpdateRequest(BaseModel):
    """编辑单条知识请求 (original_text 与 question/answer 双形态互斥, 设计 D4)"""

    id: int = Field(..., description="知识 id")
    original_text: Optional[str] = Field(default=None, description="原始文本 (纯文本形态, 与 question/answer 互斥)")
    question: Optional[str] = Field(default=None, description="问题 (QA 形态, 与 answer 必须同时传入)")
    answer: Optional[str] = Field(default=None, description="回答 (QA 形态, 与 question 必须同时传入)")
    status: Optional[int] = Field(default=None, description="状态: 0=禁用, 1=启用")
    business_module: Optional[str] = Field(default=None, max_length=100, description="业务模块名 (≤100 字符)")
    hotness: Optional[int] = Field(default=None, ge=0, le=9, description="热度标记 0-9")

    @field_validator("business_module", mode="before")
    @classmethod
    def _check_business_module_length(cls, v: Any, info: ValidationInfo) -> Any:
        """
        业务模块名长度上限校验 (与新增同限, 按原始长度不 strip; None 跳过)

        :param v: 字段原始值 (可能非 str)
        :type v: Any
        :param info: 校验上下文 (含字段名)
        :type info: ValidationInfo
        :return: 原值
        :rtype: Any
        :raises AppException: 长度超过 100 字符
        """
        return _ensure_varchar_limit(v, info.field_name)

    @field_validator("question", "answer")
    @classmethod
    def _check_qa_length(cls, v: Optional[str], info: ValidationInfo) -> Optional[str]:
        """
        QA 形态字段长度上限校验 (与新增同限, 设计 D10)
        None 跳过; strip 与非空/互斥校验在 service 层, schema 层不回写

        :param v: 字段原始值 (未传为 None)
        :type v: Optional[str]
        :param info: 校验上下文 (含字段名, 用于取长度上限)
        :type info: ValidationInfo
        :return: 原值 (仅校验不归一化)
        :rtype: Optional[str]
        :raises AppException: strip 后长度超过该字段上限
        """
        if v is None:
            return v
        limit = _QA_FIELD_LIMITS.get(info.field_name)
        if limit is not None and len(v.strip()) > limit:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message=f"{_QA_FIELD_LABELS.get(info.field_name, info.field_name)}超长, 上限 {limit} 字符",
            )
        return v


# ── 状态切换 ──────────────────────────────────────────────


class SetStatusRequest(BaseModel):
    """状态切换请求"""

    id: int = Field(..., description="知识 id")
    status: int = Field(..., description="目标状态: 0=禁用, 1=启用")


# ── 删除 ──────────────────────────────────────────────────


class DeleteRequest(BaseModel):
    """删除请求"""

    id: int = Field(..., description="知识 id")
