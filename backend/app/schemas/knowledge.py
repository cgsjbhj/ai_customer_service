#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 Pydantic 契约 (请求/响应)

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CSTBaseModel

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


# ── 编辑 ──────────────────────────────────────────────────


class KnowledgeUpdateRequest(BaseModel):
    """编辑单条知识请求"""

    id: int = Field(..., description="知识 id")
    original_text: Optional[str] = Field(default=None, description="原始文本")
    status: Optional[int] = Field(default=None, description="状态: 0=禁用, 1=启用")
    business_module: Optional[str] = Field(default=None, description="业务模块名")
    hotness: Optional[int] = Field(default=None, ge=0, le=9, description="热度标记 0-9")


# ── 状态切换 ──────────────────────────────────────────────


class SetStatusRequest(BaseModel):
    """状态切换请求"""

    id: int = Field(..., description="知识 id")
    status: int = Field(..., description="目标状态: 0=禁用, 1=启用")


# ── 删除 ──────────────────────────────────────────────────


class DeleteRequest(BaseModel):
    """删除请求"""

    id: int = Field(..., description="知识 id")
