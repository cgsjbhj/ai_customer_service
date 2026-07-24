#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: query.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 基础查询对象 ActiveQuery, 自动携带 is_deleted=0 过滤, 类似 Django Manager

from typing import Any, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.models.base import Base


class ActiveQuery[ModelT: Base]:
    """
    基础查询对象, 所有 select 自动附带 is_deleted == 0 过滤条件
    子 repository 通过 self.query 访问, 只需链式追加业务条件即可
    """

    def __init__(self, model: type[ModelT], db: AsyncSession) -> None:
        self.model = model
        self.db = db

    # ------------------------------------------------------------------
    # 查询构造
    # ------------------------------------------------------------------

    def select(self, *entities: Any) -> Select:
        """
        返回已自带 is_deleted == 0 的 Select 语句
        :param entities: 可选, 指定查询的实体/列, 默认 self.model
        :return: Select 语句
        :rtype: Select
        """
        stmt = select(*entities) if entities else select(self.model)
        return stmt.where(self.model.is_deleted == 0)  # type: ignore[arg-type]

    def count_stmt(self, *whereclause: Any) -> Select:
        """
        返回已自带 is_deleted == 0 的 COUNT Select 语句
        :param whereclause: 可选, 额外 WHERE 条件
        :return: Select[Tuple[int]]
        """
        stmt = (
            select(func.count())
            .select_from(self.model)
            .where(
                self.model.is_deleted == 0  # type: ignore[arg-type]
            )
        )
        if whereclause:
            stmt = stmt.where(*whereclause)
        return stmt

    # ------------------------------------------------------------------
    # 便捷查询方法
    # ------------------------------------------------------------------

    async def get_by_id(self, id_: int) -> Optional[ModelT]:
        """
        按主键查询 (已过滤已删除)
        :param id_: 主键值
        :return: 模型实例, 不存在或已删除则 None
        """
        result = await self.db.execute(
            self.select().where(self.model.id == id_)  # type: ignore[arg-type]
        )
        return result.scalar_one_or_none()

    async def count(self, *whereclause: Any) -> int:
        """
        统计活跃记录数 (已过滤已删除)
        :param whereclause: 可选, 额外 WHERE 条件
        :return: 记录总数
        """
        result = await self.db.execute(self.count_stmt(*whereclause))
        return result.scalar_one()

    async def paginate(
        self,
        page: int = 1,
        page_size: int = 20,
        *,
        order_by: Any = None,
        **kwargs: Any,
    ) -> Tuple[List[ModelT], int]:
        """
        分页查询活跃记录
        :param page: 页码, 从 1 开始
        :param page_size: 每页条数
        :param order_by: 排序表达式, 默认 model.id.desc()
        :param kwargs: 额外 WHERE 条件关键字 (field=value), 自动取列名
        :return: (当前页记录列表, 总数)
        """
        # 构造查询
        stmt = self.select()
        count_where: list = []

        for field, value in kwargs.items():
            col = getattr(self.model, field, None)
            if col is not None:
                stmt = stmt.where(col == value)
                count_where.append(col == value)

        # 统计总数
        total = await self.count(*count_where)

        # 排序 & 分页
        if order_by is None:
            order_by = self.model.id.desc()  # type: ignore[arg-type]
        stmt = stmt.order_by(order_by).offset((page - 1) * page_size).limit(page_size)

        items = list((await self.db.execute(stmt)).scalars().all())
        return items, total
