#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: exceptions.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 业务异常基类、统一错误响应与全局异常处理器

import re
from typing import Any, Dict, Optional

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.constants import ErrorCode
from utils.logger_setup import logger

# HTTP 状态码到业务错误码的兜底映射
_STATUS_TO_CODE: Dict[int, ErrorCode] = {
    400: ErrorCode.INVALID_REQUEST,
    401: ErrorCode.UNAUTHORIZED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    500: ErrorCode.INTERNAL_ERROR,
}

# 凭据类 JSON 键脱敏正则 (CWE-532 防护): 命中 password/token/secret/api_key/access_key 等词干的键, 其值遮蔽为 ***
_REDACT_PATTERN = re.compile(
    r'("(?:[a-z_]*(?:password|passwd|pwd|token|secret|api_?key|access_key|credential)[a-z_]*)"\s*:\s*)'
    r'("[^"]*"|[^,}\s]+)',
    re.IGNORECASE,
)


def _redact_sensitive_fields(text: str) -> str:
    """
    遮蔽文本中常见凭据类 JSON 字段的值 (如 password/token/secret/api_key)

    :param text: 待脱敏文本
    :type text: str
    :return: 凭据值被替换为 *** 的文本
    :rtype: str
    """
    return _REDACT_PATTERN.sub(r'\1"***"', text)


class AppException(Exception):
    """业务异常基类, 业务层 SHALL 抛出其子类而非直接返回 HTTPException"""

    def __init__(
        self,
        code: int = ErrorCode.INTERNAL_ERROR,
        message: str = "服务内部错误",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: Optional[Any] = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        super().__init__(message)


def build_error_body(
    code: int,
    msg: str,
    data: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    构造统一响应体 (错误响应专用, code 非 0)
    :param code: 业务错误码 (非 0)
    :type code: int
    :param msg: 人类可读消息
    :type msg: str
    :param data: 错误详情, 默认为 None
    :type data: Optional[Any]
    :return: 统一响应结构 {code, msg, data}
    :rtype: Dict[str, Any]
    """
    return {
        "code": code,
        "msg": msg,
        "data": jsonable_encoder(data) if data is not None else None,
    }


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """
    处理业务异常 AppException
    :param request: 请求对象
    :type request: Request
    :param exc: 业务异常
    :type exc: AppException
    :return: 统一错误响应
    :rtype: JSONResponse
    """
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_body(exc.code, exc.message, exc.details),
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """
    将 HTTP 异常 (含路由 404 等 starlette 抛出的异常) 映射为统一错误响应
    :param request: 请求对象
    :type request: Request
    :param exc: HTTP 异常
    :type exc: StarletteHTTPException
    :return: 统一错误响应
    :rtype: JSONResponse
    """
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_body(code, str(exc.detail)),
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    将请求参数校验异常映射为统一错误响应 (422), 并记录原始请求体与字段级错误详情日志
    :param request: 请求对象
    :type request: Request
    :param exc: 校验异常
    :type exc: RequestValidationError
    :return: 统一错误响应
    :rtype: JSONResponse
    """
    body_bytes = await request.body()
    body_text = body_bytes.decode("utf-8", errors="replace")
    logger.warning(
        f"请求参数校验失败: {request.method} {request.url.path}, "
        f"body={_redact_sensitive_fields(body_text[:2000])}(len={len(body_text)}), errors={exc.errors()}"
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=build_error_body(ErrorCode.INVALID_REQUEST, "请求参数校验失败", data=exc.errors()),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    未捕获异常兜底, 返回 500 且不向客户端泄露堆栈
    :param request: 请求对象
    :type request: Request
    :param exc: 未预期异常
    :type exc: Exception
    :return: 统一错误响应
    :rtype: JSONResponse
    """
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=build_error_body(ErrorCode.INTERNAL_ERROR, "服务内部错误"),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """
    向应用注册全部全局异常处理器
    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
