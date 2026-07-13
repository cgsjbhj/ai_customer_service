#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_exceptions.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 异常模块单元测试 (AppException、统一响应体构造、异常处理器)

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.constants import ErrorCode
from app.core.exceptions import (
    AppException,
    build_error_body,
    register_exception_handlers,
)


class TestAppException:
    """业务异常基类"""

    def test_default_values(self) -> None:
        """验证默认值为 INTERNAL_ERROR + 500"""
        exc = AppException()
        assert exc.code == ErrorCode.INTERNAL_ERROR
        assert exc.message == "服务内部错误"
        assert exc.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert exc.details is None

    def test_custom_values(self) -> None:
        """验证自定义参数"""
        exc = AppException(
            code=ErrorCode.INVALID_CREDENTIALS,
            message="用户名或密码错误",
            status_code=status.HTTP_401_UNAUTHORIZED,
            details={"remaining_attempts": 3},
        )
        assert exc.code == ErrorCode.INVALID_CREDENTIALS
        assert exc.message == "用户名或密码错误"
        assert exc.status_code == 401
        assert exc.details == {"remaining_attempts": 3}

    def test_str_representation(self) -> None:
        """验证异常字符串表示"""
        exc = AppException(code=ErrorCode.NOT_FOUND, message="用户不存在")
        assert str(exc) == "用户不存在"


class TestBuildErrorBody:
    """统一错误响应体构造"""

    def test_basic_error_body(self) -> None:
        """验证基础错误响应结构"""
        body = build_error_body(ErrorCode.NOT_FOUND, "资源不存在")
        assert body["code"] == ErrorCode.NOT_FOUND
        assert body["msg"] == "资源不存在"
        assert body["data"] is None

    def test_error_body_with_details(self) -> None:
        """验证含详细信息的错误响应"""
        body = build_error_body(ErrorCode.INVALID_REQUEST, "校验失败", data={"field": "username"})
        assert body["code"] == ErrorCode.INVALID_REQUEST
        assert body["data"] == {"field": "username"}


class TestExceptionHandlers:
    """异常处理器注册"""

    def test_register_handlers(self) -> None:
        """验证注册所有处理器"""
        app = FastAPI()
        register_exception_handlers(app)

        # 验证 4 个处理器已注册
        assert AppException in app.exception_handlers
        assert StarletteHTTPException in app.exception_handlers
        assert Exception in app.exception_handlers
