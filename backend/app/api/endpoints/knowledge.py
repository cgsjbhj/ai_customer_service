#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 API 端点 (全部 POST 方法)
import hashlib

from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis_client
from app.models.user import User
from app.repositories.file_record_repository import FileRecordRepository
from app.schemas.common import ApiResponse, success
from app.schemas.knowledge import (
    DeleteRequest,
    ImportTaskResponse,
    KnowledgeCreateRequest,
    KnowledgeItem,
    KnowledgeListRequest,
    KnowledgeListResponse,
    KnowledgeUpdateRequest,
    SetStatusRequest,
)
from app.services import knowledge_service
from app.services.knowledge_strategies import supported_file_types
from utils.cos_uploader import get_cos_uploader

router = APIRouter(tags=["knowledge"])

# 文件扩展名 → MIME 类型 (上传 COS 对象时指定 ContentType)
_FILE_MIME_TYPES = {
    "txt": "text/plain",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _extract_cos_key(access_url: str) -> str:
    """
    从 COS 访问地址提取对象 Key

    访问地址格式固定为 https://{bucket}.cos.{region}.myqcloud.com/{key},
    取 myqcloud.com/ 之后的整段即对象 Key。

    :param access_url: COS 访问地址
    :type access_url: str
    :return: COS 对象 Key
    :rtype: str
    """
    return access_url.split("myqcloud.com/", 1)[1]


@router.post("/knowledge/import", response_model=ApiResponse[ImportTaskResponse])
async def import_knowledge(
    file: UploadFile,
    knowledge_base_id: str = Form(...),
    business_module: str = Form(""),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ImportTaskResponse]:
    """
    导入知识文件 (异步任务)

    接口仅校验: 文件类型 + 文件大小。校验通过后计算文件级 file_md5/file_size_kb,
    抢 lock:file_md5:{md5} 做内容寻址去重: 命中复用既有 COS 对象与 file_record,
    未命中则上传 COS 并登记 file_record(ref_count=0, 已上传), 随后发布 Redis Stream 异步任务。
    不写本地磁盘, 不阻塞等待导入完成。

    :param file: 上传的文件 (仅支持 txt/csv/xlsx, ≤10MB)
    :param knowledge_base_id: 知识库 id
    :param business_module: 业务模块名 (可选)
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 任务 ID + 提示
    """
    file_name = file.filename or "unknown"
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""

    # 校验文件类型
    if ext not in supported_file_types():
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message=f"不支持的文件类型: .{ext}, 仅支持 {', '.join(supported_file_types())}",
        )

    # 校验文件大小
    max_bytes = settings.KNOWLEDGE_MAX_FILE_SIZE_MB * 1024 * 1024
    content = await file.read()
    if not content:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message="文件内容为空",
        )
    if len(content) > max_bytes:
        raise AppException(
            code=ErrorCode.INVALID_REQUEST,
            message=f"文件大小超过限制 ({settings.KNOWLEDGE_MAX_FILE_SIZE_MB}MB)",
        )

    file_md5 = hashlib.md5(content).hexdigest()
    file_size_kb = max(1, len(content) // 1024)

    # 抢文件级 md5 锁, 串行化同 md5 的并发上传 (设计 Decision 4)
    # 非阻塞抢锁 (SET NX EX): 抢不到说明同 md5 并发上传正在进行, 直接拒绝让客户端重试。
    # 严禁无锁进入去重临界区 (查+传+插), 否则并发双插产生重复 file_record (孤儿行)。
    # 上下文管理器自动释放锁, 业务代码无需手动 release。
    # TTL=180s 是临界区上限假设: 单次上传 (≤10MB) 应远低于此; 若上传耗时超 180s, 锁过期后
    # 并发请求会进入临界区 (COS key 确定性 + 上传幂等, 但 DB 行可能双份) — Decision 4 已知 trade-off。
    redis_client = await get_redis_client(0)
    async with redis_client.lock(f"lock:file_md5:{file_md5}") as token:
        if token is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="文件正在处理中, 请稍后重试",
            )
        repo = FileRecordRepository(db)
        existing = await repo.find_by_md5(file_md5)
        if existing is not None:
            # 命中: 复用既有 COS 对象与 file_record, 不重新上传
            cos_key = existing.file_key
            file_record_id = existing.id
        else:
            # 未命中: 上传 COS 并登记 file_record (ref_count=0, upload_status=已上传)
            upload = await get_cos_uploader().upload_bytes(
                content,
                module_name="knowledge",
                file_name=file_name,
                file_md5=file_md5,
                content_type=_FILE_MIME_TYPES.get(ext, "application/octet-stream"),
            )
            record = await repo.insert(
                uploader=current_user.username,
                file_name=file_name,
                file_size_kb=file_size_kb,
                file_md5=file_md5,
                ref_count=0,
                file_key=_extract_cos_key(upload.access_url),
                download_url=upload.access_url,
                upload_source=1,
                upload_status=3,
                file_type=ext,
                business_module="knowledge",
            )
            await db.commit()
            cos_key = _extract_cos_key(upload.access_url)
            file_record_id = record.id

    # 发布异步导入任务 (载荷含 cos_key + file_record_id, 不含本地路径)
    result = await knowledge_service.import_knowledge(
        cos_key=cos_key,
        file_record_id=file_record_id,
        file_name=file_name,
        uploader=current_user.username,
        knowledge_base_id=knowledge_base_id,
        business_module=business_module,
    )
    return success(result)


@router.post("/knowledge/create", response_model=ApiResponse[KnowledgeItem])
async def create_knowledge(
    req: KnowledgeCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[KnowledgeItem]:
    """
    手工新增单条 QA 知识 (同步双写 PG + Qdrant)

    与文件导入互不影响: 不上传文件、不关联 file_record, 内容查重命中时显式报错;
    相同内容的并发请求经 lock:qa_md5:{md5} 短锁串行化 (设计 D3/D5)。

    :param req: 新增请求 (question/answer/knowledge_base_id 必填)
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 新建的知识条目
    """
    record = await knowledge_service.create_knowledge_qa(db=db, req=req, uploader=current_user.username)
    return success(KnowledgeItem.model_validate(record))


@router.post("/knowledge/list", response_model=ApiResponse[KnowledgeListResponse])
async def list_knowledge(
    req: KnowledgeListRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[KnowledgeListResponse]:
    """
    知识列表 (游标分页 + 多条件过滤)
    :param req: 查询请求
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 知识列表 + 下一页游标
    """
    items, next_cursor = await knowledge_service.list_knowledge(
        db=db,
        cursor=req.cursor,
        page_size=req.page_size,
        uploader=req.uploader,
        business_module=req.business_module,
        status=req.status,
        keyword=req.keyword,
    )
    return success(
        KnowledgeListResponse(
            items=[KnowledgeItem.model_validate(item) for item in items],
            next_cursor=next_cursor,
            page_size=req.page_size,
        )
    )


@router.post("/knowledge/update", response_model=ApiResponse[KnowledgeItem])
async def update_knowledge(
    req: KnowledgeUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[KnowledgeItem]:
    """
    编辑单条知识 (原始文本 + 部分元数据)
    :param req: 更新请求
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 更新后的知识
    """
    record = await knowledge_service.update_knowledge(db=db, req=req)
    return success(KnowledgeItem.model_validate(record))


@router.post("/knowledge/set-status", response_model=ApiResponse[KnowledgeItem])
async def set_knowledge_status(
    req: SetStatusRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[KnowledgeItem]:
    """
    启用/禁用单条知识
    :param req: 状态切换请求
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 更新后的知识
    """
    record = await knowledge_service.set_knowledge_status(db=db, req=req)
    return success(KnowledgeItem.model_validate(record))


@router.post("/knowledge/delete", response_model=ApiResponse[None])
async def delete_knowledge(
    req: DeleteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """
    物理删除单条知识
    :param req: 删除请求
    :param db: 数据库 session
    :param current_user: 当前用户
    :return: 空响应
    """
    await knowledge_service.delete_knowledge(db=db, knowledge_id=req.id)
    return success(msg="删除成功")
