#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: main.py
# @Author: 金松
# @Date: 2026/7/10
# @Desc: 异步任务消费者独立进程启动入口 (初始化日志 + 连接 Redis + 启动 broker 消费循环)
# 用法: cd backend && uv run python -m consumer.main
import asyncio
from typing import List, Tuple

import redis.asyncio as aioredis
from faststream import FastStream

from app.core.config import settings
from consumer.agent_task_consumer import AgentTaskConsumer
from consumer.chat_incremental_consumer import ChatIncrementalConsumer
from consumer.conversation_persistence_consumer import ConversationPersistenceConsumer
from consumer.knowledge_import_consumer import KnowledgeImportConsumer
from consumer.redis_streams_adapter import RedisStreamsAdapter
from consumer.webhook_agent_consumer import WebhookAgentConsumer
from utils.constants import (
    CHAT_INCREMENTAL_GROUP,
    CHAT_INCREMENTAL_STREAM,
    CONSUMER_GROUP,
    KNOWLEDGE_IMPORT_GROUP,
    KNOWLEDGE_IMPORT_STREAM,
    TASK_STREAM,
    WEBHOOK_GROUP,
    WEBHOOK_TASK_STREAM,
)
from utils.logger_setup import logger

# 过期 pending 阈值 (毫秒): 超过此 idle 视为上一轮 hang 残留, 启动时 XACK 清理
# 取值需大于单消息正常处理耗时 (LLM_REQUEST_TIMEOUT=120s + 检索/IO 余量, 取 5 分钟)
_STALE_PENDING_MS: int = 300_000


def build_app() -> FastStream:
    """
    装配消费者进程: 构建进程级 Redis Streams 适配器, 注册全部业务消费者, 返回可运行的 FastStream 应用

    将装配逻辑从 main() 中拆出, 使其可在不连接 Redis 的前提下被单元测试断言 (订阅数量/队列覆盖)。

    :return: 已注册全部业务消费者订阅的 FastStream 应用
    :rtype: FastStream
    """
    adapter = RedisStreamsAdapter()
    for consumer in (
        AgentTaskConsumer(),
        ConversationPersistenceConsumer(),
        KnowledgeImportConsumer(),
        WebhookAgentConsumer(),
        ChatIncrementalConsumer(),
    ):
        adapter.register_consumer(consumer)
    return FastStream(adapter.broker)


async def _purge_stale_pending() -> None:
    """
    消费者启动前清理过期 pending 消息 (idle > _STALE_PENDING_MS)

    场景: 上一轮进程处理某消息时 hang (历史 LLM 无超时), 消息停留 PEL; 重启后若不清理,
    该消息会再次投递并占用 worker 槽位 (虽 max_workers 并发, 旧 hang 消息仍逐条阻塞)。

    :return: None
    :rtype: None
    """
    targets: List[Tuple[str, str]] = [
        (TASK_STREAM, CONSUMER_GROUP),
        (KNOWLEDGE_IMPORT_STREAM, KNOWLEDGE_IMPORT_GROUP),
        (WEBHOOK_TASK_STREAM, WEBHOOK_GROUP),
        (CHAT_INCREMENTAL_STREAM, CHAT_INCREMENTAL_GROUP),
    ]
    client = aioredis.from_url(settings.FASTSTREAM_REDIS_URL)
    try:
        for stream, group in targets:
            try:
                pending = await client.xpending_range(stream, group, "-", "+", count=1000)
            except Exception as exc:  # group/stream 不存在 (首次启动), 跳过
                logger.warning(f"查询 pending 失败, 跳过: stream={stream}, err={exc}")
                continue
            stale_ids = [p["message_id"] for p in pending if (p.get("time_since_delivered") or 0) > _STALE_PENDING_MS]
            if stale_ids:
                await client.xack(stream, group, *stale_ids)
                logger.warning(f"清理过期 pending: stream={stream}, group={group}, count={len(stale_ids)}")
    finally:
        await client.aclose()


def main() -> None:
    """
    启动消费者进程: 先清理上一轮残留的过期 pending, 再启动 FastStream 消费循环 (阻塞)

    日志已由 utils/logger_setup 在导入时初始化 (含 request-id 注入)。
    """
    logger.info(f"启动消费者进程: stream={TASK_STREAM}, group={CONSUMER_GROUP}")
    app = build_app()
    asyncio.run(_purge_stale_pending())
    try:
        asyncio.run(app.run())
    finally:
        # 优雅关闭企微推送单例连接池 (未初始化时为幂等空操作)
        from app.core.wecom_app_client import close_wecom_client

        asyncio.run(close_wecom_client())


if __name__ == "__main__":
    main()
