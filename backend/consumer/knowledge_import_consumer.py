#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge_import_consumer.py
# @Author: 金松
# @Date: 2026/7/23
# @Desc: 消费 JSON 知识导入任务 (COS 下载解析, 异常分类: 瞬时 RETRY / 永久 DROP)

import asyncio
import json
from typing import Any, ClassVar, Dict

from qcloud_cos import CosClientError, CosServiceError

from app.core.exceptions import AppException
from app.services.knowledge_service import execute_import
from consumer.base_consumer import (
    BaseConsumer,
    PermanentConsumerError,
    TransientConsumerError,
)
from consumer.queue_names import KNOWLEDGE_IMPORT_QUEUE
from utils.logger_setup import logger


class KnowledgeImportConsumer(BaseConsumer):
    """消费知识导入任务: 从 COS 下载解析, 异常按瞬时/永久分类。"""

    queue_name: ClassVar[str] = KNOWLEDGE_IMPORT_QUEUE
    max_workers: ClassVar[int] = 10

    def unpack_message(self, raw_message: bytes) -> Dict[str, Any]:
        """
        解包并校验知识导入 JSON 契约 (cos_key + file_record_id)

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
            "cos_key",
            "file_name",
            "uploader",
            "knowledge_base_id",
        ):
            field_value = payload.get(field_name)
            if not isinstance(field_value, str) or not field_value:
                raise ValueError(f"知识导入任务缺少有效 {field_name}")

        file_record_id = payload.get("file_record_id")
        if not isinstance(file_record_id, int) or file_record_id <= 0:
            raise ValueError("知识导入任务缺少有效 file_record_id")
        payload["file_record_id"] = file_record_id

        business_module = payload.get("business_module", "")
        if not isinstance(business_module, str):
            raise ValueError("知识导入任务 business_module 必须是字符串")
        payload["business_module"] = business_module
        return payload

    async def process_message(self, payload: Any) -> None:
        """
        执行知识导入并记录结果, 异常按类型分类 (瞬时 RETRY / 永久 DROP)

        - CosClientError/CosServiceError (COS 下载失败) -> Transient (RETRY)
        - AppException (向量化服务不可用等业务瞬时异常) -> Transient (RETRY)
        - ValueError (文件格式错误/无法解析) -> Permanent (DROP)
        - 其他未分类异常 (含 DB 瞬时错误) -> Transient (RETRY), 避免消息丢失

        :param payload: 已校验的知识导入任务字典
        :type payload: Any
        :return: None
        :rtype: None
        :raises TransientConsumerError: 瞬时异常, 不应确认消息
        :raises PermanentConsumerError: 永久异常, 应丢弃并确认消息
        :raises asyncio.CancelledError: 当消费任务取消时继续传播取消信号
        """
        task: Dict[str, Any] = payload
        task_id = task["task_id"]
        cos_key = task["cos_key"]
        file_record_id = task["file_record_id"]
        file_name = task["file_name"]
        uploader = task["uploader"]

        logger.info(f"开始知识库导入: task_id={task_id}, file={file_name}, uploader={uploader}")

        try:
            result = await execute_import(
                cos_key=cos_key,
                file_record_id=file_record_id,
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
        except (CosClientError, CosServiceError) as exc:
            logger.error(f"COS 下载失败: task_id={task_id}, error={exc}", exc_info=True)
            raise TransientConsumerError(f"COS 下载失败: task_id={task_id}") from exc
        except AppException as exc:
            logger.error(f"知识库导入瞬时失败: task_id={task_id}, error={exc}", exc_info=True)
            raise TransientConsumerError(f"知识库导入瞬时失败: task_id={task_id}") from exc
        except ValueError as exc:
            logger.error(f"知识库导入文件格式错误: task_id={task_id}, error={exc}", exc_info=True)
            raise PermanentConsumerError(f"知识库导入文件格式错误: task_id={task_id}") from exc
        except Exception as exc:
            logger.error(f"知识库导入未知异常: task_id={task_id}, error={exc}", exc_info=True)
            raise TransientConsumerError(f"知识库导入失败: task_id={task_id}") from exc
