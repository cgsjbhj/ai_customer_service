#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: common.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 统一响应包装 ApiResponse、分页响应、分页查询参数与成功响应辅助函数

from datetime import datetime, timedelta, timezone
from typing import Generic, List, Optional, TypeVar

from pydantic import BaseModel, Field

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

T = TypeVar("T")

# 东八区
_CST = timezone(timedelta(hours=8))


def _cst_encoder(dt: datetime) -> str:
    """将 UTC datetime 转换为东八区并格式化为 yyyy-MM-dd HH:mm:ss"""
    if dt.tzinfo is not None:
        dt = dt.astimezone(_CST)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


class CSTBaseModel(BaseModel):
    """基类: datetime 字段统一输出为东八区时间"""

    model_config = {"json_encoders": {datetime: _cst_encoder}}


class ApiResponse(CSTBaseModel, Generic[T]):
    """
    统一响应包装
    :ivar code: 业务码, 0 表示成功, 非 0 为 1xxx 业务错误码
    :ivar msg: 人类可读消息
    :ivar data: 业务数据 (成功) 或错误详情 (错误)
    """

    code: int = 0
    msg: str = "ok"
    data: Optional[T] = None

    model_config = {"json_encoders": {datetime: _cst_encoder}}


class PageMeta(BaseModel):
    """分页元信息"""

    page: int
    page_size: int
    total: int


class PageResponse(CSTBaseModel, Generic[T]):
    """
    统一分页响应 (扩展 ApiResponse, 额外携带分页元信息)
    :ivar code: 业务码, 成功恒为 0
    :ivar msg: 人类可读消息
    :ivar data: 当前页数据列表
    :ivar meta: 分页元信息
    """

    code: int = 0
    msg: str = "ok"
    data: Optional[List[T]] = None
    meta: Optional[PageMeta] = None

    model_config = {"json_encoders": {datetime: _cst_encoder}}


class PaginationParams(BaseModel):
    """
    分页查询参数 (作为 endpoint 依赖时, 字段自动映射为 query 参数)
    :ivar page: 页码, 从 1 开始
    :ivar page_size: 每页条数, 受 MAX_PAGE_SIZE 上限约束
    """

    page: int = Field(default=1, ge=1, description="页码, 从 1 开始")
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="每页条数")


def success(data: Optional[T] = None, msg: str = "ok") -> ApiResponse[T]:
    """
    构造成功响应 (code=0)
    :param data: 业务数据
    :type data: Optional[T]
    :param msg: 消息, 默认 "ok"
    :type msg: str
    :return: code=0 的统一响应
    :rtype: ApiResponse[T]
    """
    return ApiResponse(code=0, msg=msg, data=data)
