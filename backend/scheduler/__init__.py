#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/__init__.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 定时调度任务包 — 独立进程, 基于 Asyncz + RedisStore 运行固定后台维护任务

# ⚠ 任务模块的 @task 注册不再依赖本包导入副作用。
#    改在 scheduler.scheduler.run_scheduler() 内显式调用 load_task_modules() 加载，
#    以避免「import scheduler 即连带加载任务模块 → jieba.initialize()」破坏 C-SDK 预加载顺序。
#    新增任务：在对应子包用 @task 声明后，到 scheduler/scheduler.py 的 _TASK_MODULES 元组追加一行。
