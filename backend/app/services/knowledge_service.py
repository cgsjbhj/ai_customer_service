#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge_service.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库业务编排层 (导入/列表/编辑/状态切换/删除)

import hashlib
import json
import time
import uuid
from typing import List, Optional, Tuple

from qdrant_client.models import PointStruct
from redis.asyncio import Redis as AIORedis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import ErrorCode
from app.core.database import AsyncSessionLocal
from app.core.exceptions import AppException
from app.core.qdrant import get_qdrant_client
from app.models.knowledge import Knowledge
from app.repositories.file_record_repository import FileRecordRepository
from app.repositories.knowledge import KnowledgeRepository
from app.schemas.knowledge import (
    ImportResult,
    ImportTaskResponse,
    KnowledgeUpdateRequest,
    SetStatusRequest,
)
from app.services.embedding_service import embed_texts
from app.services.file_record_service import cleanup_if_zero
from app.services.knowledge_strategies import get_strategy
from utils.constants import KNOWLEDGE_IMPORT_STREAM
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger


def _compute_md5(text: str) -> str:
    """
    计算文本 MD5
    :param text: 原始文本
    :return: MD5 hex 字符串
    """
    return hashlib.md5(text.encode("utf-8")).hexdigest()


# ── 异步导入 (消费者进程调用) ────────────────────────────


async def execute_import(
    cos_key: str,
    file_record_id: int,
    file_name: str,
    uploader: str,
    knowledge_base_id: str,
    business_module: str = "",
) -> ImportResult:
    """
    异步执行文件导入: 从 COS 下载字节 -> 分段 -> 去重 -> 向量化 -> 存储 (PG + Qdrant)
    由消费者进程调用。写 Knowledge 时携带 file_record_id, 并在同一事务内
    将 file_record.ref_count 增加实际新增 (文本 content_md5 去重后) 的条数。

    :param cos_key: COS 对象 Key (download_bytes 下载源)
    :param file_record_id: 文件资产主键 (写 Knowledge 溯源 + ref_count 累加)
    :param file_name: 原始文件名
    :param uploader: 上传人
    :param knowledge_base_id: 知识库 id
    :param business_module: 业务模块名
    :return: 导入结果统计
    :rtype: ImportResult
    """
    # 解析文件类型
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""

    # 从 COS 下载文件字节 (download_bytes 内部已 asyncio.to_thread, 不阻塞事件循环)
    content = await get_cos_uploader().download_bytes(cos_key)
    if not content:
        return ImportResult(total=0)

    # 策略模式: 加载 + 分段
    strategy = get_strategy(ext)
    chunks = strategy.load_and_split(content, file_name)
    total = len(chunks)

    if total == 0:
        return ImportResult(total=0)

    async with AsyncSessionLocal() as db:
        now_ms = int(time.time() * 1000)
        repo = KnowledgeRepository(db)
        result = ImportResult(total=total)

        knowledge_records: List[Knowledge] = []
        texts_to_embed: List[str] = []

        for chunk in chunks:
            md5 = _compute_md5(chunk.text)
            dup_count = await repo.count_by_md5(md5)
            if dup_count > 0:
                result.skipped += 1
                result.errors.append(f"行{chunk.line_number}: 内容重复 (MD5: {md5[:8]}...)")
                continue

            record = Knowledge(
                file_record_id=file_record_id,
                file_name=file_name,
                line_number=chunk.line_number,
                uploader=uploader,
                upload_time=now_ms,
                last_modified_time=now_ms,
                upload_source=1,
                file_type=ext,
                knowledge_base_id=knowledge_base_id,
                content_md5=md5,
                business_module=business_module,
                status=1,
                original_text=chunk.text,
                answer=chunk.metadata.get("answer", ""),
                question=chunk.metadata.get("question", ""),
                content_size=len(chunk.text),
                recall_count=0,
                hotness=0,
            )
            knowledge_records.append(record)
            texts_to_embed.append(chunk.text)

        if not knowledge_records:
            await db.commit()
            return result

        try:
            vectors = await embed_texts(texts_to_embed)
        except Exception as e:
            raise AppException(
                code=ErrorCode.INTERNAL_ERROR,
                message=f"向量化服务调用失败: {str(e)}",
            ) from e

        points: List[PointStruct] = []
        for record in knowledge_records:
            db.add(record)

        await db.flush()

        qc = await get_qdrant_client()
        for i, record in enumerate(knowledge_records):
            point = PointStruct(
                id=record.id,
                vector=vectors[i],
                payload={
                    "knowledge_id": record.id,
                    "knowledge_base_id": record.knowledge_base_id,
                    "file_name": record.file_name,
                    "business_module": record.business_module or "",
                    "status": record.status,
                    "uploader": record.uploader,
                },
            )
            points.append(point)

        if points:
            await qc.upsert(
                collection_name=settings.QDRANT_COLLECTION,
                points=points,
            )

        success_count = len(knowledge_records)
        # 同一事务内 ref_count 累加 (实际新增条数, 文本级去重后的 success 计数)
        if file_record_id is not None:
            await FileRecordRepository(db).increment_ref(file_record_id, success_count)

        await db.commit()
        result.success = success_count
        return result


# ── API 导入 (端点调用, 仅校验并发布任务) ────────────────


async def import_knowledge(
    cos_key: str,
    file_record_id: int,
    file_name: str,
    uploader: str,
    knowledge_base_id: str,
    business_module: str = "",
) -> ImportTaskResponse:
    """
    导入入口 (API 端点调用): 校验后直接发布 Redis Stream 任务
    实际导入由消费者进程异步执行
    :param cos_key: COS 对象 Key
    :param file_record_id: 文件资产主键
    :param file_name: 原始文件名
    :param uploader: 上传人
    :param knowledge_base_id: 知识库 id
    :param business_module: 业务模块名 (可选)
    :return: 异步任务响应 (task_id + 提示)
    :rtype: ImportTaskResponse
    """
    redis_url = settings.FASTSTREAM_REDIS_URL

    task_id = str(uuid.uuid4())
    payload = {
        "task_id": task_id,
        "cos_key": cos_key,
        "file_record_id": file_record_id,
        "file_name": file_name,
        "uploader": uploader,
        "knowledge_base_id": knowledge_base_id,
        "business_module": business_module or "",
    }

    r = AIORedis.from_url(redis_url, decode_responses=True)
    await r.xadd(KNOWLEDGE_IMPORT_STREAM, {"data": json.dumps(payload)})
    await r.aclose()

    return ImportTaskResponse(task_id=task_id, message="导入任务已提交")


# ── 列表 ─────────────────────────────────────────────────


async def list_knowledge(
    db: AsyncSession,
    cursor: Optional[int] = None,
    page_size: int = 20,
    uploader: Optional[str] = None,
    business_module: Optional[str] = None,
    status: Optional[int] = None,
    keyword: Optional[str] = None,
) -> Tuple[List[Knowledge], Optional[int]]:
    """
    游标分页查询知识列表
    :param db: 数据库 session
    :param cursor: 游标
    :param page_size: 每页条数
    :param uploader: 上传人过滤
    :param business_module: 业务模块名过滤
    :param status: 状态过滤
    :param keyword: 原始文本关键字
    :return: (知识列表, 下一页游标)
    """
    repo = KnowledgeRepository(db)
    return await repo.cursor_list(
        cursor=cursor,
        page_size=page_size,
        uploader=uploader,
        business_module=business_module,
        status=status,
        keyword=keyword,
    )


# ── 编辑 ─────────────────────────────────────────────────


async def update_knowledge(
    db: AsyncSession,
    req: KnowledgeUpdateRequest,
) -> Knowledge:
    """
    编辑单条知识
    :param db: 数据库 session
    :param req: 更新请求
    :return: 更新后的知识
    :raises AppException: 知识不存在
    """
    repo = KnowledgeRepository(db)
    record = await repo.get_active_by_id(req.id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="知识不存在",
        )

    updated = False
    if req.original_text is not None:
        record.original_text = req.original_text
        record.content_size = len(req.original_text)
        record.content_md5 = _compute_md5(req.original_text)
        updated = True
    if req.status is not None:
        record.status = req.status
        updated = True
    if req.business_module is not None:
        record.business_module = req.business_module
        updated = True
    if req.hotness is not None:
        record.hotness = req.hotness
        updated = True

    if updated:
        record.last_modified_time = int(time.time() * 1000)
        if req.original_text is not None:
            try:
                vector = (await embed_texts([record.original_text]))[0]
                qc = await get_qdrant_client()
                await qc.upsert(
                    collection_name=settings.QDRANT_COLLECTION,
                    points=[
                        PointStruct(
                            id=record.id,
                            vector=vector,
                            payload={
                                "knowledge_id": record.id,
                                "knowledge_base_id": record.knowledge_base_id,
                                "file_name": record.file_name,
                                "business_module": record.business_module or "",
                                "status": record.status,
                                "uploader": record.uploader,
                            },
                        )
                    ],
                )
            except Exception as e:
                raise AppException(
                    code=ErrorCode.INTERNAL_ERROR,
                    message=f"向量化服务调用失败: {str(e)}",
                ) from e

    await repo.update(record)
    await db.commit()
    return record


# ── 状态切换 ──────────────────────────────────────────────


async def set_knowledge_status(
    db: AsyncSession,
    req: SetStatusRequest,
) -> Knowledge:
    """
    切换知识状态 (启用/禁用)
    :param db: 数据库 session
    :param req: 状态切换请求
    :return: 更新后的知识
    :raises AppException: 知识不存在
    """
    repo = KnowledgeRepository(db)
    record = await repo.get_active_by_id(req.id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="知识不存在",
        )

    record.status = req.status
    record.last_modified_time = int(time.time() * 1000)
    await repo.update(record)
    await db.commit()

    qc = await get_qdrant_client()
    await qc.set_payload(
        collection_name=settings.QDRANT_COLLECTION,
        payload={"status": req.status},
        points=[req.id],
    )

    return record


# ── 删除 ──────────────────────────────────────────────────


async def delete_knowledge(
    db: AsyncSession,
    knowledge_id: int,
) -> None:
    """
    物理删除知识 (PG + Qdrant), 并联动 file_record.ref_count 递减

    流程 (设计 Decision 5/6):
    - 同一事务内: 物理删 Knowledge + file_record.ref_count 减 1 (RETURNING 取新值);
      file_record_id 为 NULL (历史数据) 时跳过联动。
    - 事务 commit 之后 (事务外): 新值 <= 0 时调用 cleanup_if_zero 归零清理
      (锁内双检后物理删 COS 对象 + 物理删 file_record; COS 删除失败标记 pending_delete_at)。
      COS 删除是网络 IO, 绝不能放进 delete 的 DB 事务内。

    :param db: 数据库 session
    :param knowledge_id: 知识 id
    :raises AppException: 知识不存在
    """
    repo = KnowledgeRepository(db)
    record = await repo.get_active_by_id(knowledge_id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="知识不存在",
        )

    file_record_id = record.file_record_id
    new_ref: Optional[int] = None

    await repo.physical_delete(knowledge_id)
    if file_record_id is not None:
        # 同一事务内 ref_count 减 1, RETURNING 取减后的新值
        new_ref = await FileRecordRepository(db).decrement_ref_returning(file_record_id)
    await db.commit()

    # 事务外归零清理 (含 COS 网络 IO, 必须在 delete 事务 commit 之后)
    if file_record_id is not None and new_ref is not None and new_ref <= 0:
        try:
            await cleanup_if_zero(db, file_record_id)
            # 持久化清理结果: 物理删 file_record 行或 mark_pending_delete
            await db.commit()
        except Exception:
            # 归零清理失败 (DB 瞬时错误等非 COS 异常): Knowledge 已删除并提交,
            # 不应让删除接口冒 500 让用户误以为删除失败。rollback 清理 PG aborted 状态;
            # 清理留待 scheduler 兜底 (cleanup_if_zero 内 COS 失败已 mark pending)。
            logger.exception(f"删除知识后归零清理失败, 留待 scheduler 兜底: file_record_id={file_record_id}")
            await db.rollback()

    qc = await get_qdrant_client()
    await qc.delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=[knowledge_id],
    )
