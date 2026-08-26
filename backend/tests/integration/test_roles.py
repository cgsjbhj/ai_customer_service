#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_roles.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 角色管理端点集成测试 (列表/新增/编辑/删除)

from httpx import AsyncClient

from app.core.constants import ErrorCode


class TestListRoles:
    """GET /roles — 角色列表"""

    async def test_list_roles_success(self, auth_client: AsyncClient) -> None:
        """验证已登录用户可获取角色列表"""
        resp = await auth_client.get("/roles?page=1&page_size=20")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert isinstance(body["data"], list)
        assert "meta" in body

    async def test_list_roles_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证访问返回 401"""
        resp = await db_client.get("/roles")
        assert resp.status_code == 401


class TestCreateRole:
    """POST /roles — 新增角色"""

    async def test_create_role_success(self, auth_client: AsyncClient) -> None:
        """验证创建角色成功"""
        resp = await auth_client.post(
            "/roles",
            json={
                "name": "测试角色",
                "code": "test-role",
                "description": "集成测试创建的角色",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["name"] == "测试角色"
        assert body["data"]["code"] == "test-role"

    async def test_create_role_duplicate_code(self, auth_client: AsyncClient) -> None:
        """验证重复编码返回 400"""
        # 先创建
        await auth_client.post("/roles", json={"name": "角色A", "code": "dup-code"})
        # 再创建同编码
        resp = await auth_client.post("/roles", json={"name": "角色B", "code": "dup-code"})
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == 4101  # CODE_EXISTS

    async def test_create_role_duplicate_name(self, auth_client: AsyncClient) -> None:
        """验证重复名称返回 400"""
        await auth_client.post("/roles", json={"name": "同名角色", "code": "code-a"})
        resp = await auth_client.post("/roles", json={"name": "同名角色", "code": "code-b"})
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == 4102  # NAME_EXISTS

    async def test_create_admin_role_twice(self, auth_client: AsyncClient) -> None:
        """验证创建第二个管理员角色返回 400"""
        first = await auth_client.post(
            "/roles",
            json={
                "name": "管理员0",
                "code": "admin-0",
                "is_admin": True,
            },
        )
        assert first.status_code == 200
        resp = await auth_client.post(
            "/roles",
            json={
                "name": "管理员1",
                "code": "admin-1",
                "is_admin": True,
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.ADMIN_ROLE_EXISTS


class TestUpdateRole:
    """PATCH /roles/{role_id} — 编辑角色"""

    async def test_update_role_name(self, auth_client: AsyncClient) -> None:
        """验证编辑角色名称成功"""
        create = await auth_client.post(
            "/roles",
            json={
                "name": "原名",
                "code": "update-role",
            },
        )
        rid = create.json()["data"]["id"]

        resp = await auth_client.patch(f"/roles/{rid}", json={"name": "新名称"})
        assert resp.status_code == 200
        assert resp.json()["data"]["name"] == "新名称"

    async def test_update_role_not_found(self, auth_client: AsyncClient) -> None:
        """验证编辑不存在的角色返回 404"""
        resp = await auth_client.patch("/roles/99999", json={"name": "不存在"})
        assert resp.status_code == 404


class TestDeleteRole:
    """DELETE /roles/{role_id} — 删除角色"""

    async def test_delete_role_without_users(self, auth_client: AsyncClient) -> None:
        """验证删除无关联用户的角色成功"""
        create = await auth_client.post(
            "/roles",
            json={
                "name": "待删角色",
                "code": "to-delete",
            },
        )
        rid = create.json()["data"]["id"]

        resp = await auth_client.delete(f"/roles/{rid}")
        assert resp.status_code == 200

    async def test_delete_admin_role(self, auth_client: AsyncClient, db_session) -> None:
        """验证删除管理员角色返回 403"""
        from sqlalchemy import select

        from app.models.role import Role

        result = await db_session.execute(select(Role).where(Role.code == "admin"))
        admin_role = result.scalar_one_or_none()
        if admin_role is None:
            # 无 admin role，先创建一个
            create = await auth_client.post(
                "/roles",
                json={
                    "name": "管理员角色",
                    "code": "admin",
                    "is_admin": True,
                },
            )
            rid = create.json()["data"]["id"]
        else:
            rid = admin_role.id

        resp = await auth_client.delete(f"/roles/{rid}")
        assert resp.status_code == 403
        body = resp.json()
        assert body["code"] == ErrorCode.ADMIN_ROLE_NOT_DELETABLE
