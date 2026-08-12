#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge_import_consumer.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 知识导入消费者契约校验与异常分类单测 (瞬时 RETRY / 永久 DROP)

import json
from unittest.mock import AsyncMock, patch

import pytest
from qcloud_cos import CosServiceError

from app.core.exceptions import AppException
from consumer.base_consumer import ConsumerResult
from consumer.knowledge_import_consumer import KnowledgeImportConsumer

_COS_KEY = "ai-customer-service/knowledge/2026-08-03/faq.txt"


def _valid_task() -> bytes:
    """
    构建合法知识导入任务消息
    :return: 任务字节串
    :rtype: bytes
    """
    return json.dumps(
        {
            "task_id": "task-1",
            "cos_key": _COS_KEY,
            "file_record_id": 1,
            "file_name": "faq.txt",
            "uploader": "tester",
            "knowledge_base_id": "base-1",
            "business_module": "售后",
        }
    ).encode()


class TestUnpackMessage:
    """unpack_message 契约校验 (cos_key + file_record_id)"""

    async def test_valid_message_returns_payload(self) -> None:
        consumer = KnowledgeImportConsumer()
        payload = consumer.unpack_message(_valid_task())
        assert payload["cos_key"] == _COS_KEY
        assert payload["file_record_id"] == 1
        assert payload["business_module"] == "售后"

    @pytest.mark.parametrize(
        "raw",
        [
            b"not-json",
            json.dumps(
                {
                    "task_id": "t",
                    "file_record_id": 1,
                    "file_name": "a.txt",
                    "uploader": "u",
                    "knowledge_base_id": "kb",
                }
            ).encode(),  # 缺 cos_key
            json.dumps(
                {
                    "task_id": "t",
                    "cos_key": "k",
                    "file_name": "a.txt",
                    "uploader": "u",
                    "knowledge_base_id": "kb",
                }
            ).encode(),  # 缺 file_record_id
            json.dumps(
                {
                    "task_id": "t",
                    "cos_key": "k",
                    "file_record_id": "not-int",
                    "file_name": "a.txt",
                    "uploader": "u",
                    "knowledge_base_id": "kb",
                }
            ).encode(),  # file_record_id 非 int
            json.dumps(
                {
                    "task_id": "t",
                    "cos_key": "k",
                    "file_record_id": 0,
                    "file_name": "a.txt",
                    "uploader": "u",
                    "knowledge_base_id": "kb",
                }
            ).encode(),  # file_record_id <= 0
        ],
    )
    async def test_invalid_contract_is_dropped(self, raw: bytes) -> None:
        result = await KnowledgeImportConsumer().consume(raw)
        assert result is ConsumerResult.DROP


class TestProcessMessageClassification:
    """process_message 异常分类: 瞬时 RETRY / 永久 DROP"""

    async def test_cos_download_failure_is_retried(self) -> None:
        err = CosServiceError(
            method="GET",
            message="<Error><Code>NoSuchKey</Code></Error>",
            status_code=404,
        )
        with patch(
            "consumer.knowledge_import_consumer.execute_import",
            new=AsyncMock(side_effect=err),
        ):
            result = await KnowledgeImportConsumer().consume(_valid_task())
        assert result is ConsumerResult.RETRY

    async def test_app_exception_is_retried(self) -> None:
        exc = AppException(code=1000, message="向量化服务调用失败")
        with patch(
            "consumer.knowledge_import_consumer.execute_import",
            new=AsyncMock(side_effect=exc),
        ):
            result = await KnowledgeImportConsumer().consume(_valid_task())
        assert result is ConsumerResult.RETRY

    async def test_value_error_is_dropped(self) -> None:
        with patch(
            "consumer.knowledge_import_consumer.execute_import",
            new=AsyncMock(side_effect=ValueError("不支持的文件类型: pdf")),
        ):
            result = await KnowledgeImportConsumer().consume(_valid_task())
        assert result is ConsumerResult.DROP
