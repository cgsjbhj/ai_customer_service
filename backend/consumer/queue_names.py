#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: queue_names.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 定义与消息中间件无关的消费者逻辑队列名称

AGENT_TASK_QUEUE: str = "agent_task"
CONVERSATION_PERSIST_QUEUE: str = "conversation_persistence"
KNOWLEDGE_IMPORT_QUEUE: str = "knowledge_import"
WEBHOOK_AGENT_TASK_QUEUE: str = "webhook_agent_task"
CHAT_INCREMENTAL_QUEUE: str = "chat_incremental"
