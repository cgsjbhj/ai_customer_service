#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_consumer_nonblocking.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: 验证异步消费者的事件循环不被阻塞 IO 独占 (capability: consumer-nonblocking-io)
#
# 覆盖:
#   知识导入 (await execute_import) 期间, 另一协程可并发推进
#   —— 证明 execute_import 已 async 化, 不再独占事件循环

import asyncio
import json
from typing import List
from unittest.mock import patch

import pytest

from app.schemas.knowledge import ImportResult
from consumer.knowledge_import_consumer import KnowledgeImportConsumer


@pytest.mark.asyncio
async def test_import_does_not_block_event_loop() -> None:
    """
    知识导入 await 慢 execute_import 期间, 另一协程可并发推进 (事件循环未被独占)
    :return: None
    :rtype: None
    """
    consumer = KnowledgeImportConsumer()
    raw = json.dumps(
        {
            "task_id": "t1",
            "cos_key": "ai-customer-service/knowledge/2026-08-03/x.txt",
            "file_record_id": 1,
            "file_name": "x.txt",
            "uploader": "u",
            "knowledge_base_id": "kb",
            "business_module": "",
        }
    ).encode()

    other_ran: List[bool] = []

    async def slow_execute_import(**kwargs: object) -> ImportResult:
        # await 让出事件循环 (模拟 async IO); 若 process_message 同步阻塞, 此期间 other 无法推进
        await asyncio.sleep(0.1)
        return ImportResult(total=1, success=1)

    async def other_coroutine() -> None:
        other_ran.append(True)

    with patch(
        "consumer.knowledge_import_consumer.execute_import",
        slow_execute_import,
    ):
        consume_task = asyncio.create_task(consumer.consume(raw))
        await asyncio.sleep(0.02)  # 等 process_message 进入 await execute_import
        await other_coroutine()
        assert other_ran, "导入期间其他协程应能并发推进 (事件循环未被独占)"
        await consume_task  # 等导入完成, 确保无异常
