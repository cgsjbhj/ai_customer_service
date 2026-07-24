#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge_repository.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 Repository 单元测试

import pytest
from sqlalchemy import select

from app.models.knowledge import Knowledge
from app.repositories.knowledge import KnowledgeRepository


@pytest.mark.usefixtures("db_session")
class TestKnowledgeRepository:
    """知识库 Repository 单元测试"""

    async def _create_knowledge(self, db_session, **kwargs) -> Knowledge:
        """Helper: 创建一条知识记录"""
        defaults = {
            "file_name": "test.txt",
            "line_number": 1,
            "uploader": "admin",
            "upload_time": 1700000000000,
            "last_modified_time": 1700000000000,
            "upload_source": 1,
            "file_type": "txt",
            "knowledge_base_id": "kb-001",
            "content_md5": "abc123",
            "business_module": "test",
            "status": 1,
            "original_text": "测试内容",
            "answer": "",
            "question": "",
            "content_size": 4,
            "recall_count": 0,
            "hotness": 0,
        }
        defaults.update(kwargs)
        record = Knowledge(**defaults)
        db_session.add(record)
        await db_session.flush()
        return record

    async def test_add_and_get(self, db_session):
        """测试新增和查询"""
        repo = KnowledgeRepository(db_session)
        record = await self._create_knowledge(db_session)
        got = await repo.get_active_by_id(record.id)
        assert got is not None
        assert got.original_text == "测试内容"
        assert got.status == 1

    async def test_get_not_found(self, db_session):
        """测试查询不存在的记录"""
        repo = KnowledgeRepository(db_session)
        got = await repo.get_active_by_id(99999)
        assert got is None

    async def test_physical_delete(self, db_session):
        """测试物理删除"""
        repo = KnowledgeRepository(db_session)
        record = await self._create_knowledge(db_session)
        record_id = record.id

        # 物理删除
        await repo.physical_delete(record_id)
        await db_session.commit()

        # 查询应该返回 None
        got = await repo.get_active_by_id(record_id)
        assert got is None

        # 直接从数据库检查: 记录应该彻底消失 (不是 is_deleted=1)
        stmt = select(Knowledge).where(Knowledge.id == record_id)
        result = await db_session.execute(stmt)
        assert result.scalar_one_or_none() is None

    async def test_cursor_list_empty(self, db_session):
        """测试空数据时游标分页"""
        repo = KnowledgeRepository(db_session)
        items, next_cursor = await repo.cursor_list()
        assert items == []
        assert next_cursor is None

    async def test_cursor_list_pagination(self, db_session):
        """测试游标分页"""
        repo = KnowledgeRepository(db_session)
        # 创建 5 条记录
        for i in range(5):
            await self._create_knowledge(db_session, original_text=f"内容{i}", line_number=i)

        # 每页 2 条
        page1, c1 = await repo.cursor_list(page_size=2)
        assert len(page1) == 2
        assert c1 is not None  # 有下一页

        page2, c2 = await repo.cursor_list(cursor=c1, page_size=2)
        assert len(page2) == 2

        page3, c3 = await repo.cursor_list(cursor=c2, page_size=2)
        assert len(page3) == 1  # 最后 1 条
        assert c3 is None  # 无更多

    async def test_cursor_list_filter_uploader(self, db_session):
        """测试按上传人过滤"""
        repo = KnowledgeRepository(db_session)
        await self._create_knowledge(db_session, uploader="alice", original_text="alice内容")
        await self._create_knowledge(db_session, uploader="bob", original_text="bob内容")

        items, _ = await repo.cursor_list(uploader="alice")
        assert len(items) == 1
        assert items[0].uploader == "alice"

    async def test_cursor_list_filter_status(self, db_session):
        """测试按状态过滤"""
        repo = KnowledgeRepository(db_session)
        await self._create_knowledge(db_session, status=1, original_text="启用")
        await self._create_knowledge(db_session, status=0, original_text="禁用")

        items, _ = await repo.cursor_list(status=0)
        assert len(items) == 1
        assert items[0].status == 0

    async def test_cursor_list_filter_business_module(self, db_session):
        """测试按业务模块名过滤"""
        repo = KnowledgeRepository(db_session)
        await self._create_knowledge(db_session, business_module="module_a", original_text="A")
        await self._create_knowledge(db_session, business_module="module_b", original_text="B")

        items, _ = await repo.cursor_list(business_module="module_a")
        assert len(items) == 1
        assert items[0].business_module == "module_a"

    async def test_cursor_list_keyword_search(self, db_session):
        """测试关键字搜索"""
        repo = KnowledgeRepository(db_session)
        await self._create_knowledge(db_session, original_text="今天天气真好")
        await self._create_knowledge(db_session, original_text="明天会更好")
        await self._create_knowledge(db_session, original_text="完全无关的内容")

        items, _ = await repo.cursor_list(keyword="天气")
        assert len(items) == 1
        assert "天气" in items[0].original_text

        items2, _ = await repo.cursor_list(keyword="更好")
        assert len(items2) == 1
        assert "更好" in items2[0].original_text

        items3, _ = await repo.cursor_list(keyword="天")
        assert len(items3) == 2

    async def test_count_by_md5(self, db_session):
        """测试 MD5 去重计数"""
        repo = KnowledgeRepository(db_session)
        md5 = "unique_md5_hash"
        await self._create_knowledge(db_session, content_md5=md5, original_text="重复内容")

        count = await repo.count_by_md5(md5)
        assert count == 1

        count2 = await repo.count_by_md5("nonexistent")
        assert count2 == 0
