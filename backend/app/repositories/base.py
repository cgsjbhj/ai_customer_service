#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: base.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 泛型数据访问基类, 封装基础 CRUD, 子类传入具体模型即可复用

from typing import Optional

from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base
from app.repositories.query import ActiveQuery


class BaseRepository[ModelT: Base]:
    """泛型数据访问基类, 业务 repository 继承本类并传入具体模型"""

    def __init__(self, model: type[ModelT], db: AsyncSession) -> None:
        self.model = model
        self.db = db
        self.query = ActiveQuery(model, db)

    async def get_by_id(self, id_: int) -> Optional[ModelT]:
        """
        按主键查询 (已过滤已删除)
        :param id_: 主键值
        :type id_: int
        :return: 模型实例, 不存在或已删除则 None
        :rtype: Optional[ModelT]
        """
        return await self.query.get_by_id(id_)

    async def add(self, instance: ModelT) -> ModelT:
        """
        新增实例并 flush
        :param instance: 待新增模型实例
        :type instance: ModelT
        :return: 刷新后的模型实例
        :rtype: ModelT
        """
        self.db.add(instance)
        await self.db.flush()
        await self.db.refresh(instance)
        return instance

    async def update(self, instance: ModelT) -> ModelT:
        """
        提交已修改的托管实例 (调用前已在实例上修改属性)
        :param instance: 已修改的模型实例
        :type instance: ModelT
        :return: 刷新后的模型实例
        :rtype: ModelT
        """
        await self.db.flush()
        await self.db.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        """
        逻辑删除实例 (设置 is_deleted = 1)
        :param instance: 待删除模型实例
        :type instance: ModelT
        :return: None
        :rtype: None
        """
        instance.is_deleted = 1
        await self.db.flush()

    async def delete_by_id(self, id_: int) -> None:
        """
        按主键逻辑删除 (无需先加载实例)
        :param id_: 主键值
        :type id_: int
        :return: None
        :rtype: None
        """
        await self.db.execute(
            sa_update(self.model).where(self.model.id == id_).values(is_deleted=1)  # type: ignore[arg-type]
        )
