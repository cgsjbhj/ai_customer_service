#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registration_code_service.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 注册码管理业务逻辑 (列表/新增/删除)

import secrets
from enum import IntEnum
from typing import List, Optional, Tuple

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.registration_code import RegistrationCode
from app.repositories.registration_code import RegistrationCodeRepository
from app.schemas.registration_code import RegistrationCodeCreate

# 自动生成注册码时的最大查重重试次数
_MAX_GEN_ATTEMPTS = 10
# 自动生成注册码长度因子 (token_urlsafe(8) ≈ 11 字符)
_CODE_ENTROPY = 8


class RegistrationCodeErrorCode(IntEnum):
    """
    注册码域管理业务错误码
    说明: constants.py 因任务 scope 隔离未含管理冲突码, 暂定义于此
    """

    CODE_DUPLICATE = 5101  # 注册码已存在


def _code_not_found() -> AppException:
    """
    构造注册码不存在的业务异常
    :return: NOT_FOUND 业务异常
    :rtype: AppException
    """
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="注册码不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


async def _generate_unique_code(repo: RegistrationCodeRepository) -> str:
    """
    生成全局唯一的注册码 (循环查重, 超过上限则抛错)
    :param repo: 注册码 repository
    :return: 未被占用的注册码字符串
    :rtype: str
    :raises AppException: 重试上限耗尽
    """
    for _ in range(_MAX_GEN_ATTEMPTS):
        code = secrets.token_urlsafe(_CODE_ENTROPY)
        if await repo.get_by_code(code) is None:
            return code
    raise AppException(
        code=ErrorCode.INTERNAL_ERROR,
        message="生成唯一注册码失败, 请重试",
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


async def list_codes(
    db: AsyncSession,
    page: int,
    page_size: int,
    code_status: Optional[int] = None,
) -> Tuple[List[RegistrationCode], int]:
    """
    分页查询注册码, 支持按状态过滤
    :param db: 数据库 session
    :param page: 页码
    :param page_size: 每页条数
    :param code_status: 状态过滤 (可选, RegistrationCodeStatus 值)
    :return: (注册码列表, 总数)
    :rtype: Tuple[List[RegistrationCode], int]
    """
    return await RegistrationCodeRepository(db).list_paginated(page, page_size, code_status)


async def create_code(db: AsyncSession, req: RegistrationCodeCreate) -> RegistrationCode:
    """
    新增注册码: 用户提供 code 则查重, 否则自动生成唯一 code; 重复时返回业务错误
    :param db: 数据库 session
    :param req: 创建请求 (code 可空, 空则自动生成; quantity 必填)
    :return: 新建注册码 (ORM, status 默认可用)
    :rtype: RegistrationCode
    :raises AppException: 注册码已存在
    """
    repo = RegistrationCodeRepository(db)
    if req.code:
        code = req.code
        if await repo.get_by_code(code) is not None:
            raise AppException(
                code=RegistrationCodeErrorCode.CODE_DUPLICATE,
                message="注册码已存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    else:
        code = await _generate_unique_code(repo)

    instance = RegistrationCode(code=code, quantity=req.quantity)
    instance = await repo.add(instance)
    await db.commit()
    return instance


async def delete_code(db: AsyncSession, code_id: int) -> RegistrationCode:
    """
    删除注册码 (未使用与已使用均允许删除, 行为一致)
    :param db: 数据库 session
    :param code_id: 注册码 id
    :return: 被删注册码快照 (ORM)
    :rtype: RegistrationCode
    :raises AppException: 注册码不存在
    """
    repo = RegistrationCodeRepository(db)
    instance = await repo.get_by_id(code_id)
    if instance is None:
        raise _code_not_found()

    await repo.delete(instance)
    await db.commit()
    return instance
