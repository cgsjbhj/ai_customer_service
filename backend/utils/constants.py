#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: utils/constants.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 后端公用常量池 — 与业务无关的中间件/队列/缓存常量, 供 utils 子模块及消费者入口共享

# ──────────────────────────────────────────────
# Redis Stream 任务队列
# ──────────────────────────────────────────────
# 与生产者/消费者约定的 Stream 名称
TASK_STREAM: str = "task_stream"

# 消费者组名称 (XGROUP CREATE 时使用)
CONSUMER_GROUP: str = "gm-workers"

# FastStream Redis 连接 URL 默认值 (环境变量 FASTSTREAM_REDIS_URL 优先级更高)
DEFAULT_REDIS_URL: str = "redis://:foobared@127.0.0.1:6379/1"

# ──────────────────────────────────────────────
# 未读回答缓存 (Redis Hash)
# ──────────────────────────────────────────────
# Redis Hash key 前缀: answer:unread:{session_id}
UNREAD_KEY_PREFIX: str = "answer:unread:"

# 未读缓存 TTL (秒)
UNREAD_TTL: int = 600
