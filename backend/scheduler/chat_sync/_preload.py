#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: _preload.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 企微 C-SDK 预加载模块 — 在导入任何 utils.* 之前调用 ctypes.CDLL()
#
# ⚠ 关键 Bug 说明
#    在 python:3.12-slim 容器环境中, 如果在导入 utils.logger_setup 等模块
#    之后才调用 ctypes.CDLL(), libc 内存分配器会进入不一致状态, 导致随后的
#    free() 调用崩溃 (free(): invalid pointer).
#
#    因此必须在任何 utils.* 模块 import 之前预加载 .so.
#    各进程入口 (scheduler.main, 未来可能有的 FastAPI 启动脚本等) 应作为
#    第一条 import 引入本模块.
#
# 用法:
#   from scheduler.chat_sync._preload import PRELOADED_LIB, PRELOADED_LIB_PATH
#
# 线程安全: ctypes.CDLL 在模块加载时执行一次, Python GIL 保证安全.
import contextlib
import ctypes
import os

PRELOADED_LIB_PATH: str = os.environ.get("WEWORK_SDK_LIB_PATH", "./lib/libWeWorkFinanceSdk_C.so")

PRELOADED_LIB: ctypes.CDLL | None = None
with contextlib.suppress(OSError):
    PRELOADED_LIB = ctypes.CDLL(PRELOADED_LIB_PATH)
