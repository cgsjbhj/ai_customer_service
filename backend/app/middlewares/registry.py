#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registry.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 中间件注册聚合函数 — 新增中间件先在该模块引入 setup 函数，再在 _SETUP_ORDER 中声明注册顺序

from fastapi import FastAPI

from app.middlewares.cors import setup_cors_middleware
from app.middlewares.request_id import setup_request_id_middleware
from app.middlewares.request_log import setup_request_log_middleware

# 注册顺序（靠前的先执行）
# 注意: Starlette 逆序处理中间件栈 — 最后注册的为最外层(最先执行)
# 因此 request_id 必须放最后，确保其优先于 request_log 设置上下文
_SETUP_ORDER = [
    setup_cors_middleware,
    setup_request_log_middleware,
    setup_request_id_middleware,
]


def register_middlewares(app: FastAPI) -> None:
    """
    按序注册所有中间件 (FastAPI 内部逆序处理, 越需优先执行的越放后面)
    新增中间件时：
      1. 在 app/middlewares/ 下新建模块，实现 setup_<name>_middleware(app) 函数
      2. 在本模块顶部 import
      3. 将函数加入 _SETUP_ORDER 列表

    :param app: FastAPI 应用实例
    :type app: FastAPI
    :return: None
    :rtype: None
    """
    for setup_fn in _SETUP_ORDER:
        setup_fn(app)
