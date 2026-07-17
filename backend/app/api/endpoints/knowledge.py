#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 API 端点 (全部 POST 方法)
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.user import User
from app.schemas.common import ApiResponse, success
from app.schemas.knowledge import (
    DeleteRequest,
    ImportTaskResponse,
    KnowledgeItem,
    KnowledgeListRequest,
    KnowledgeListResponse,
    KnowledgeUpdateRequest,
    SetStatusRequest,
)
from app.services import knowledge_service
from app.services.knowledge_strategies import supported_file_types

router = APIRouter(tags=["knowledge"])


@router.post("/knowledge/import", response_model=ApiResponse[ImportTaskResponse])
async def import_knowledge(
    file: UploadFile,
    knowledge_base_id: str = Form(...),
    business_module: str = Form(""),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ImportTaskResponse]:
    """
    导入知识文件 (异步任务)
    接口仅校验: 文件类型 + 文件大小, 校验通过后保存到磁盘并发布异步导入任务
    :param file: 上传的文件 (仅支持 txt/csv/xlsx, ≤10MB)
    :param knowledge_base_id: 知识库 id
    :param business_module: 业务模块名 (可选)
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

    # 保存到磁盘
    upload_dir = settings.KNOWLEDGE_UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_name = f"{timestamp}_{uuid.uuid4().hex[:8]}_{file_name}"
    file_path = os.path.join(upload_dir, safe_name)
    with open(file_path, "wb") as f:
        f.write(content)

    # 发布异步任务
    result = await knowledge_service.import_knowledge(
        file_path=file_path,
        file_name=file_name,
        uploader=current_user.username,
        knowledge_base_id=knowledge_base_id,
        business_module=business_module,
    )
    return success(result)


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
