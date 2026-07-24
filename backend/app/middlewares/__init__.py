#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 中间件包 — 所有中间件在此包下新增，通过 registry.register_middlewares(app) 统一注册

from app.middlewares.registry import register_middlewares

__all__ = ["register_middlewares"]
