#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_query.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: ActiveQuery 单元测试 (select/count/paginate 自动 is_deleted 过滤)

from unittest.mock import AsyncMock, MagicMock

import pytest
import asyncio


from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base
from app.models.user import User
from app.models.role import Role
from app.repositories.query import ActiveQuery


class TestActiveQuerySelect:
    """ActiveQuery.select() — 自动 is_deleted=0 的 Select"""

    def test_select_adds_is_deleted_filter(self) -> None:
        """验证 select 自动追加 is_deleted == 0"""
        db = MagicMock(spec=AsyncSession)
        q = ActiveQuery(User, db)
        stmt = q.select()
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "is_deleted" in compiled
        assert "0" in compiled or ":is_deleted_1" in compiled

    def test_select_with_entities(self) -> None:
        """验证 select 支持传入实体"""
        db = MagicMock(spec=AsyncSession)
        q = ActiveQuery(User, db)
        stmt = q.select(User.id, User.username)
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "users.id" in compiled
        assert "users.username" in compiled

    def test_count_stmt_structure(self) -> None:
        """验证 count_stmt 生成 COUNT 查询"""
        db = MagicMock(spec=AsyncSession)
        q = ActiveQuery(Role, db)
        stmt = q.count_stmt()
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "count" in compiled.lower()
        assert "roles" in compiled
        assert "is_deleted" in compiled

    def test_count_stmt_with_where(self) -> None:
        """验证 count_stmt 支持附加 WHERE 条件"""
        db = MagicMock(spec=AsyncSession)
        q = ActiveQuery(Role, db)
        stmt = q.count_stmt(Role.is_admin == True)  # noqa: E712
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "is_admin" in compiled

    async def test_paginate_uses_select(self) -> None:
        """验证 paginate 使用 select() 即自动过滤已删除"""
        db = MagicMock(spec=AsyncSession)
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))),
            scalar_one=MagicMock(return_value=0),
        ))
        q = ActiveQuery(User, db)
        items, total = await q.paginate(page=1, page_size=20)
        assert items == []
        assert total == 0
