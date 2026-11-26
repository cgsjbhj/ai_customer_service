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
from app.core.redis import get_redis_client
from app.models.knowledge import Knowledge
from app.repositories.file_record_repository import FileRecordRepository
from app.repositories.knowledge import KnowledgeRepository
from app.schemas.knowledge import (
    ImportResult,
    ImportTaskResponse,
    KnowledgeCreateRequest,
    KnowledgeUpdateRequest,
    SetStatusRequest,
)
from app.services.embedding_service import embed_texts
from app.services.file_record_service import cleanup_if_zero
from app.services.knowledge_strategies import get_strategy
from utils.constants import KNOWLEDGE_IMPORT_STREAM, STREAM_MAXLEN
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger


def _compute_md5(text: str) -> str:
    """
    计算文本 MD5
    :param text: 原始文本
    :return: MD5 hex 字符串
    """
    return hashlib.md5(text.encode("utf-8")).hexdigest()


# ── 手工新增/编辑 QA 共用辅助 ────────────────────────────

# 手工新增溯源占位值 (设计 D5): 与文件导入 (upload_source=1) 区分, 未来可按数值筛选
_MANUAL_FILE_NAME = "手工录入"
_MANUAL_FILE_TYPE = "qa"
_MANUAL_UPLOAD_SOURCE = 2


def _parse_qa_pair(question: Optional[str], answer: Optional[str]) -> Tuple[str, str]:
    """
    解析 QA 形态入参: question 与 answer 必须同时传入且 strip 后均非空 (设计 D4/spec 行为契约)
    :param question: 问题 (schema 层已做长度上限校验, 此处负责 strip 与非空)
    :type question: Optional[str]
    :param answer: 回答
    :type answer: Optional[str]
    :return: (strip 后的 question, strip 后的 answer)
    :rtype: Tuple[str, str]
    :raises AppException: 任一字段缺失, 或 strip 后为空
    """
    if question is None or answer is None:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="question 与 answer 必须同时传入",
        )
    normalized_question = question.strip()
    normalized_answer = answer.strip()
    if not normalized_question or not normalized_answer:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="question 与 answer 不能为空",
        )
    return normalized_question, normalized_answer


def _resolve_text_update(req: KnowledgeUpdateRequest) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
    """
    解析编辑请求的文本变更 (设计 D4: QA/纯文本双形态互斥, 不留兼容)
    :param req: 更新请求
    :type req: KnowledgeUpdateRequest
    :return: 无文本变更返回 None; 有变更返回 (新 original_text, question, answer),
             QA 形态下 question/answer 为 strip 后值, 纯文本形态下两者为 None
    :rtype: Optional[Tuple[str, Optional[str], Optional[str]]]
    :raises AppException: 双形态同时出现, 或 QA 形态字段不完整
    """
    qa_mode = req.question is not None or req.answer is not None
    if qa_mode and req.original_text is not None:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="question/answer 与 original_text 互斥, 只能二选一",
        )
    if not qa_mode:
        if req.original_text is None:
            return None
        return req.original_text, None, None
    normalized_question, normalized_answer = _parse_qa_pair(req.question, req.answer)
    # 拼接约定与 TxtStrategy FAQ 产物同构 (设计 D2), 向量/去重/keyword 检索均无需特判
    original_text = f"{normalized_question}\n{normalized_answer}"
    return original_text, normalized_question, normalized_answer


async def _embed_text(text: str) -> List[float]:
    """
    单文本向量化, 失败转业务异常 (embedding 客户端已设显式超时, 最坏耗时有上界, 设计 D8)
    :param text: 原始文本
    :type text: str
    :return: 向量
    :rtype: List[float]
    :raises AppException: 向量化服务调用失败
    """
    try:
        return (await embed_texts([text]))[0]
    except Exception as e:
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            message=f"向量化服务调用失败: {str(e)}",
        ) from e


async def _upsert_knowledge_point(record: Knowledge, vector: List[float]) -> None:
    """
    按 PG 主键 upsert 单个 Qdrant point (point id 与 PG 行 id 一致, payload 固定 6 字段且不含问答原文, 设计 D7)
    :param record: 知识记录 (须已持有主键 id)
    :type record: Knowledge
    :param vector: 文本向量
    :type vector: List[float]
    """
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


def _apply_metadata_updates(record: Knowledge, req: KnowledgeUpdateRequest) -> bool:
    """
    按请求改写知识记录的元数据字段 (status/business_module/hotness)
    :param record: 知识记录 (就地改写)
    :type record: Knowledge
    :param req: 更新请求
    :type req: KnowledgeUpdateRequest
    :return: 是否有任何元数据字段发生变更
    :rtype: bool
    """
    changed = False
    if req.status is not None:
        record.status = req.status
        changed = True
    if req.business_module is not None:
        record.business_module = req.business_module
        changed = True
    if req.hotness is not None:
        record.hotness = req.hotness
        changed = True
    return changed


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
    await r.xadd(
        KNOWLEDGE_IMPORT_STREAM,
        {"data": json.dumps(payload)},
        maxlen=STREAM_MAXLEN,
        approximate=True,
    )
    await r.aclose()

    return ImportTaskResponse(task_id=task_id, message="导入任务已提交")


# ── 手工新增 (API 端点调用, 同步双写) ────────────────────


async def create_knowledge_qa(db: AsyncSession, req: KnowledgeCreateRequest, uploader: str) -> Knowledge:
    """
    手工单条新增 QA 知识, 同步完成向量化 + PG 落库 + Qdrant 写入 (设计 D1/D2/D3/D5/D7)

    临界区边界 (设计 D3, 审核 C2 钉死): 锁 MUST 覆盖「查重 → 向量化 → PG COMMIT」全程。
    PG READ COMMITTED 下未提交行对并发查重不可见, 锁若在 commit 前提前释放则防双插失效;
    严禁把 embed/Qdrant 挪出临界区「优化」。锁 TTL 取默认 180s: embed 最坏耗时
    30s 超时 × (1 + 2 重试) = 90s (设计 D8), 余量覆盖 Qdrant upsert 与 PG 写入耗时,
    不照抄文件锁对「COS 上传临界区」的假设, 锁 key 前缀 lock:qa_md5 与文件锁区隔。

    :param db: 数据库 session
    :type db: AsyncSession
    :param req: 新增请求 (question/answer/knowledge_base_id 已在 schema 层 strip 归一化)
    :type req: KnowledgeCreateRequest
    :param uploader: 上传人 (当前登录用户名)
    :type uploader: str
    :return: 新建的知识记录
    :rtype: Knowledge
    :raises AppException: 抢锁失败 / 内容重复 / 向量化服务调用失败
    """
    original_text = f"{req.question}\n{req.answer}"
    md5 = _compute_md5(original_text)

    redis_client = await get_redis_client(0)
    # 非阻塞抢锁: 抢不到说明同内容并发请求正在处理, 直接拒绝让客户端重试
    async with redis_client.lock(f"lock:qa_md5:{md5}") as token:
        if token is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="内容正在处理中, 请稍后重试",
            )

        # 锁内查重: md5 命中既有条目 (含文件导入产物) 显式报错, 不静默跳过 (spec 行为契约)
        if await KnowledgeRepository(db).exists_by_md5(md5):
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="内容重复, 请勿重复录入",
            )

        # 锁内先向量化再写库: embed 失败时 PG/Qdrant 均未产生任何写入, 无需回滚补偿
        vector = await _embed_text(original_text)

        now_ms = int(time.time() * 1000)
        record = Knowledge(
            file_record_id=None,  # 手工新增不关联源文件记录 (设计 D5, 删除链路已正确跳过 ref 联动)
            file_name=_MANUAL_FILE_NAME,
            line_number=0,
            uploader=uploader,
            upload_time=now_ms,
            last_modified_time=now_ms,
            upload_source=_MANUAL_UPLOAD_SOURCE,
            file_type=_MANUAL_FILE_TYPE,
            knowledge_base_id=req.knowledge_base_id,
            content_md5=md5,
            business_module=req.business_module,
            status=1,
            original_text=original_text,
            answer=req.answer,
            question=req.question,
            content_size=len(original_text),
            recall_count=0,
            hotness=0,
        )
        db.add(record)
        # flush 拿 PG 主键作为 Qdrant point id (设计 D7 双写顺序, 与 execute_import 一致)
        await db.flush()

        await _upsert_knowledge_point(record, vector)

        # commit 必须留在锁内: 提前释放锁后未提交行对并发查重不可见, 防双插失效 (审核 C2)
        await db.commit()

    return record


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
    编辑单条知识 (QA/纯文本双形态互斥, 设计 D4)

    文本变更 (QA 形态或纯文本形态) 触发 content_md5/content_size 重算与同步重向量化,
    并在 lock:qa_md5:{新md5} 短锁内查重 (排除自身); 仅改 status/business_module/hotness
    不 embed 不查重不进锁 (设计 D3)。临界区边界同 create_knowledge_qa:
    锁覆盖「查重 → 向量化 → PG COMMIT」全程, 提前释放会因未提交行不可见而防双插失效。

    :param db: 数据库 session
    :type db: AsyncSession
    :param req: 更新请求
    :type req: KnowledgeUpdateRequest
    :return: 更新后的知识
    :rtype: Knowledge
    :raises AppException: 知识不存在 / 双形态互斥 / QA 字段不完整 / 内容重复 / 向量化服务调用失败
    """
    # 参数级校验先行 (互斥 + QA 完整性), 无效请求不查库
    resolved = _resolve_text_update(req)
    text_changed = resolved is not None

    repo = KnowledgeRepository(db)
    record = await repo.get_active_by_id(req.id)
    if record is None:
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            message="知识不存在",
        )

    if not text_changed:
        # 仅元数据编辑 (或无变更): 行为与既有实现一致, 不 embed 不查重不进锁
        if _apply_metadata_updates(record, req):
            record.last_modified_time = int(time.time() * 1000)
        await repo.update(record)
        await db.commit()
        return record

    original_text, question, answer = resolved
    md5 = _compute_md5(original_text)

    redis_client = await get_redis_client(0)
    async with redis_client.lock(f"lock:qa_md5:{md5}") as token:
        if token is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="内容正在处理中, 请稍后重试",
            )
        # 锁内查重, 排除自身 id (仅元数据编辑不会进入此处, 不会因自身既有指纹误报)
        if await repo.exists_by_md5(md5, exclude_id=record.id):
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="与其他知识内容重复, 请勿重复录入",
            )
        # 查重通过后才改写任何字段 (元数据 + 文本): 抢锁或查重失败时, 会话不留任何待写变更, 条目保持原状
        _apply_metadata_updates(record, req)
        record.last_modified_time = int(time.time() * 1000)
        if question is not None and answer is not None:
            record.question = question
            record.answer = answer
        record.original_text = original_text
        record.content_size = len(original_text)
        record.content_md5 = md5

        # 锁内同步重 embed + upsert; commit 留在锁内 (设计 D3, 审核 C2)
        vector = await _embed_text(original_text)
        await _upsert_knowledge_point(record, vector)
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

    # 事务外归零清理 (cleanup_if_zero 内部独立 commit, 调用方无需再次 commit)
    if file_record_id is not None and new_ref is not None and new_ref <= 0:
        try:
            await cleanup_if_zero(db, file_record_id)
        except Exception:
            # 归零清理异常 (DB 瞬时错误等): Knowledge 已删除并提交,
            # 不应让删除接口冒 500 让用户误以为删除失败。rollback 清理 PG aborted 状态。
            logger.exception(f"删除知识后归零清理失败, 留待 scheduler 兜底: file_record_id={file_record_id}")
            await db.rollback()

    qc = await get_qdrant_client()
    await qc.delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=[knowledge_id],
    )
