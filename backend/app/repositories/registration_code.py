#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: registration_code.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 注册码数据访问层 (纯查询/CRUD, 不含业务规则)

from typing import List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.registration_code import RegistrationCode, RegistrationCodeStatus
from app.repositories.base import BaseRepository


class RegistrationCodeRepository(BaseRepository[RegistrationCode]):
    """注册码数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(RegistrationCode, db)

    async def get_by_code(self, code: str) -> Optional[RegistrationCode]:
        """
        按注册码字符串查询 (已过滤已删除)
        :param code: 注册码
        :type code: str
        :return: 注册码实例, 不存在或已删除则 None
        :rtype: Optional[RegistrationCode]
        """
        result = await self.db.execute(
            self.query.select().where(RegistrationCode.code == code)
        )
        return result.scalar_one_or_none()

    async def get_by_code_for_update(self, code: str) -> Optional[RegistrationCode]:
        """
        按注册码字符串查询并加行级锁 (FOR UPDATE, 用于并发扣减)
        :param code: 注册码
        :type code: str
        :return: 注册码实例, 不存在或已删除则 None
        :rtype: Optional[RegistrationCode]
        """
        stmt = (
            select(RegistrationCode)
            .where(RegistrationCode.code == code, RegistrationCode.is_deleted == 0)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def list_paginated(
        self,
        page: int = 1,
        page_size: int = 20,
        status: Optional[int] = None,
    ) -> Tuple[List[RegistrationCode], int]:
        """
        分页查询注册码, 支持按状态过滤 (已过滤已删除)
        :param page: 页码, 从 1 开始
        :param page_size: 每页条数
        :param status: 状态过滤 (可选, RegistrationCodeStatus 值)
        :return: (当前页注册码列表, 总数)
        :rtype: Tuple[List[RegistrationCode], int]
        """
        stmt = self.query.select()
        count_stmt = self.query.count_stmt()
        if status is not None:
            stmt = stmt.where(RegistrationCode.status == status)
            count_stmt = count_stmt.where(RegistrationCode.status == status)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = (
            stmt.order_by(RegistrationCode.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self.db.execute(stmt)).scalars().all())
        return items, total

    async def consume(self, instance: RegistrationCode) -> RegistrationCode:
        """
        扣减注册码可用次数 (行级锁保护, 并发安全)
        若扣减后 quantity=0, 自动标记状态为 EXHAUSTED
        :param instance: 已通过 get_by_code_for_update 加锁的注册码实例
        :type instance: RegistrationCode
        :return: 更新后的注册码实例
        :rtype: RegistrationCode
        """
        instance.quantity -= 1
        if instance.quantity <= 0:
            instance.quantity = 0
            instance.status = RegistrationCodeStatus.EXHAUSTED
        return await self.update(instance)
