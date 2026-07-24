#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: GMCustomerService 后端应用包

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("gmcustomerservice")
except PackageNotFoundError:  # 未以包形式安装时 (如直接 uvicorn 运行)
    __version__ = "0.1.0"
