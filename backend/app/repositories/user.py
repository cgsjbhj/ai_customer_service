#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: user.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 用户数据访问层 (纯查询/CRUD, 不含业务规则)

from typing import List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """用户数据访问层"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(User, db)

    async def get_by_username(self, username: str) -> Optional[User]:
        """
        按用户名查询 (已过滤已删除)
        :param username: 用户名
        :type username: str
        :return: 用户实例, 不存在或已删除则 None
        :rtype: Optional[User]
        """
        result = await self.db.execute(
            self.query.select().where(User.username == username)
        )
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int = 1,
        page_size: int = 20,
        keyword: Optional[str] = None,
    ) -> Tuple[List[User], int]:
        """
        分页查询用户, 支持按用户名/邮箱关键字模糊过滤 (已过滤已删除)
        :param page: 页码, 从 1 开始
        :param page_size: 每页条数
        :param keyword: 关键字 (可选, 模糊匹配用户名或邮箱)
        :return: (当前页用户列表, 总数)
        :rtype: Tuple[List[User], int]
        """
        stmt = self.query.select()
        count_stmt = self.query.count_stmt()
        if keyword:
            pattern = f"%{keyword}%"
            cond = or_(User.username.ilike(pattern), User.email.ilike(pattern))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = stmt.order_by(User.id.desc()).offset((page - 1) * page_size).limit(page_size)
        items = list((await self.db.execute(stmt)).scalars().all())
        return items, total

    async def count_by_role_id(self, role_id: int) -> int:
        """
        统计某角色下的活跃用户数 (供角色删除前关联检查, 已过滤已删除)
        :param role_id: 角色 id
        :type role_id: int
        :return: 活跃用户数
        :rtype: int
        """
        return await self.query.count(User.role_id == role_id)

    async def set_active(self, instance: User, is_active: bool) -> User:
        """
        切换用户启用状态
        :param instance: 用户实例
        :type instance: User
        :param is_active: 目标状态
        :type is_active: bool
        :return: 更新后的用户实例
        :rtype: User
        """
        instance.is_active = is_active
        return await self.update(instance)
