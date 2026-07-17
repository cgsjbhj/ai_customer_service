#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 API 集成测试

import pytest
from httpx import AsyncClient


@pytest.mark.usefixtures("db_session")
class TestKnowledgeAPI:
    """知识库 API 集成测试"""

    # ── 导入 ────────────────────────────────────────────

    async def test_import_without_auth(self, db_client: AsyncClient):
        """未认证用户无法导入"""
        resp = await db_client.post(
            "/knowledge/import?knowledge_base_id=kb-001",
            files={"file": ("test.txt", b"hello world", "text/plain")},
        )
        assert resp.status_code in (401, 403)

    async def test_import_unsupported_type(self, auth_client: AsyncClient):
        """不支持的文件类型返回业务错误 (HTTP 200, code≠0)"""
        resp = await auth_client.post(
            "/knowledge/import?knowledge_base_id=kb-001",
            files={"file": ("test.pdf", b"%PDF-1.4...", "application/pdf")},
        )
        # 认证通过后, 服务应返回 200 (业务校验), 业务 code 非 0
        data = resp.json()
        assert resp.status_code == 200, f"期望 200, 实际 {resp.status_code}: {resp.text}"
        assert data.get("code", 0) != 0, f"期望业务 code 非 0: {data}"

    async def test_import_success(self, auth_client: AsyncClient):
        """认证后成功上传返回 ImportTaskResponse"""
        resp = await auth_client.post(
            "/knowledge/import?knowledge_base_id=kb-001",
            files={"file": ("hello.txt", b"hello world", "text/plain")},
        )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "task_id" in data
        assert "message" in data

    # ── 列表 ────────────────────────────────────────────

    async def test_list_empty(self, auth_client: AsyncClient):
        """空数据库时列表返回空"""
        resp = await auth_client.post(
            "/knowledge/list",
            json={"page_size": 10},
        )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["items"] == []
        assert data["next_cursor"] is None

    # ── Schema 验证 ─────────────────────────────────────

    async def test_list_request_validation(self, auth_client: AsyncClient):
        """分页参数校验: page_size 不能超过 100"""
        resp = await auth_client.post(
            "/knowledge/list",
            json={"page_size": 200},
        )
        # page_size=200 > 100, pydantic 会返回 422
        assert resp.status_code == 422

    async def test_set_status_validation(self, auth_client: AsyncClient):
        """状态切换请求校验: status 缺失时返回 422"""
        resp = await auth_client.post(
            "/knowledge/set-status",
            json={"id": 1},
        )
        assert resp.status_code == 422

    async def test_delete_validation(self, auth_client: AsyncClient):
        """删除请求校验: id 缺失时返回 422"""
        resp = await auth_client.post(
            "/knowledge/delete",
            json={},
        )
        assert resp.status_code == 422
