#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/__init__.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 定时调度任务包 — 独立进程, 基于 Asyncz + RedisStore 运行固定后台维护任务

# 触发任务模块 import，让 @task 装饰器在 registry 中注册。
# 新增任务：在对应子包定义 @task 装饰的 async 函数后，在此追加一行 import 即可。
import scheduler.chat_analysis.report_task  # noqa: F401
import scheduler.chat_summary.summary_task  # noqa: F401
import scheduler.chat_sync.sync_task  # noqa: F401
import scheduler.file_cleanup.cleanup_task  # noqa: F401
