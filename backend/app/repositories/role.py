#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: role.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 角色数据访问层 (纯查询/CRUD, 不含业务规则)

from typing import List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.role import Role
from app.repositories.base import BaseRepository


class RoleRepository(BaseRepository[Role]):
    """角色数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Role, db)

    async def get_by_code(self, code: str) -> Optional[Role]:
        """
        按角色编码查询 (已过滤已删除)
        :param code: 角色编码
        :type code: str
        :return: 角色实例, 不存在或已删除则 None
        :rtype: Optional[Role]
        """
        result = await self.db.execute(
            self.query.select().where(Role.code == code)
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Optional[Role]:
        """
        按角色名称查询 (已过滤已删除)
        :param name: 角色名称
        :type name: str
        :return: 角色实例, 不存在或已删除则 None
        :rtype: Optional[Role]
        """
        result = await self.db.execute(
            self.query.select().where(Role.name == name)
        )
        return result.scalar_one_or_none()

    async def get_admin_role(self) -> Optional[Role]:
        """
        查询管理员角色 (is_admin=True, 已过滤已删除)
        :return: 管理员角色实例, 不存在或已删除则 None
        :rtype: Optional[Role]
        """
        result = await self.db.execute(
            self.query.select().where(Role.is_admin == True)  # noqa: E712
        )
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int = 1,
        page_size: int = 20,
        keyword: Optional[str] = None,
    ) -> Tuple[List[Role], int]:
        """
        分页查询角色, 支持按名称/编码关键字模糊过滤 (已过滤已删除)
        :param page: 页码, 从 1 开始
        :param page_size: 每页条数
        :param keyword: 关键字 (可选, 模糊匹配名称或编码)
        :return: (当前页角色列表, 总数)
        :rtype: Tuple[List[Role], int]
        """
        stmt = self.query.select()
        count_stmt = self.query.count_stmt()
        if keyword:
            pattern = f"%{keyword}%"
            cond = or_(Role.name.ilike(pattern), Role.code.ilike(pattern))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = stmt.order_by(Role.id.desc()).offset((page - 1) * page_size).limit(page_size)
        items = list((await self.db.execute(stmt)).scalars().all())
        return items, total
