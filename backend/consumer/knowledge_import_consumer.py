#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge_import_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 消费 JSON 知识导入任务并保证临时文件清理

import asyncio
import json
import os
from typing import Any, ClassVar, Dict

from app.services.knowledge_service import execute_import
from consumer.base_consumer import BaseConsumer, PermanentConsumerError
from consumer.queue_names import KNOWLEDGE_IMPORT_QUEUE
from utils.logger_setup import logger


class KnowledgeImportConsumer(BaseConsumer):
    """消费知识导入任务并在结束时清理临时文件。"""

    queue_name: ClassVar[str] = KNOWLEDGE_IMPORT_QUEUE
    max_workers: ClassVar[int] = 10

    def unpack_message(self, raw_message: bytes) -> Dict[str, Any]:
        """
        解包并校验知识导入 JSON 契约
        :param raw_message: JSON 编码的原始消息
        :type raw_message: bytes
        :return: 知识导入任务字典
        :rtype: Dict[str, Any]
        :raises ValueError: 当消息不符合知识导入任务契约时
        """
        payload = json.loads(raw_message)
        if not isinstance(payload, dict):
            raise ValueError("知识导入任务必须是 JSON 对象")

        for field_name in (
            "task_id",
            "file_path",
            "file_name",
            "uploader",
            "knowledge_base_id",
        ):
            field_value = payload.get(field_name)
            if not isinstance(field_value, str) or not field_value:
                raise ValueError(f"知识导入任务缺少有效 {field_name}")

        business_module = payload.get("business_module", "")
        if not isinstance(business_module, str):
            raise ValueError("知识导入任务 business_module 必须是字符串")
        payload["business_module"] = business_module
        return payload

    async def process_message(self, payload: Any) -> None:
        """
        执行知识导入、记录结果并清理临时文件
        :param payload: 已校验的知识导入任务字典
        :type payload: Any
        :return: None
        :rtype: None
        :raises PermanentConsumerError: 当导入失败且当前消息应终止时
        :raises asyncio.CancelledError: 当消费任务取消时继续传播取消信号
        """
        task: Dict[str, Any] = payload
        task_id = task["task_id"]
        file_path = task["file_path"]
        file_name = task["file_name"]
        uploader = task["uploader"]

        logger.info(f"开始知识库导入: task_id={task_id}, file={file_name}, uploader={uploader}")

        try:
            result = await execute_import(
                file_path=file_path,
                file_name=file_name,
                uploader=uploader,
                knowledge_base_id=task["knowledge_base_id"],
                business_module=task["business_module"],
            )
            logger.info(
                f"知识库导入完成: task_id={task_id}, total={result.total}, "
                f"success={result.success}, skipped={result.skipped}"
            )
            for error_message in result.errors:
                logger.warning(f"  {error_message}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(f"知识库导入失败: task_id={task_id}, error={exc}", exc_info=True)
            raise PermanentConsumerError(f"知识库导入失败: task_id={task_id}") from exc
        finally:
            _remove_temporary_file(file_path)


def _remove_temporary_file(file_path: str) -> None:
    """
    删除知识导入临时文件，清理失败时只记录日志
    :param file_path: 临时文件路径
    :type file_path: str
    :return: None
    :rtype: None
    """
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"已删除临时文件: {file_path}")
    except OSError as exc:
        logger.warning(f"删除临时文件失败: {file_path}, error={exc}")
