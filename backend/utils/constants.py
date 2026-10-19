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

# 知识库导入 Stream (独立 stream, 独立消费者组)
KNOWLEDGE_IMPORT_STREAM: str = "knowledge_import_stream"
KNOWLEDGE_IMPORT_GROUP: str = "knowledge-importers"

# 对话消息持久化 Stream (WS 第3条+消息异步追加, 独立 stream + 消费者组)
PERSIST_STREAM: str = "persist_stream"
PERSIST_GROUP: str = "gm-persisters"

# Webhook 匿名任务 Stream (独立 stream + 消费者组, JSON 载荷, 不经 protobuf)
WEBHOOK_TASK_STREAM: str = "webhook_task_stream"
WEBHOOK_GROUP: str = "gm-webhook-workers"

# 聊天增量消息 Stream (采集侧持久化成功后按 date+room 发布, 独立 stream + 消费者组)
CHAT_INCREMENTAL_STREAM: str = "chat_incremental_stream"
CHAT_INCREMENTAL_GROUP: str = "gm-chat-incremental-workers"

# Stream 发布侧近似修剪上限 (XADD MAXLEN ~): 单 stream 条目数硬上限,
# 防故障期指数入队导致 Redis 内存无界增长
STREAM_MAXLEN: int = 50000
