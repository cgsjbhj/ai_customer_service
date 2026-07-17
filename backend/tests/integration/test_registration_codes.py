#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_registration_codes.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 注册码管理端点集成测试 (列表/新增/删除)

from httpx import AsyncClient


class TestListRegistrationCodes:
    """GET /registration-codes — 注册码列表"""

    async def test_list_codes_success(self, auth_client: AsyncClient) -> None:
        """验证已登录用户可获取注册码列表"""
        resp = await auth_client.get("/registration-codes?page=1&page_size=20")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert isinstance(body["data"], list)
        assert "meta" in body

    async def test_list_codes_filter_by_status(self, auth_client: AsyncClient) -> None:
        """验证按状态过滤注册码"""
        resp = await auth_client.get("/registration-codes?status=0")
        assert resp.status_code == 200

    async def test_list_codes_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证访问返回 401"""
        resp = await db_client.get("/registration-codes")
        assert resp.status_code == 401


class TestCreateRegistrationCode:
    """POST /registration-codes — 新增注册码"""

    async def test_create_code_with_custom_value(self, auth_client: AsyncClient) -> None:
        """验证指定注册码值创建成功"""
        resp = await auth_client.post(
            "/registration-codes",
            json={
                "code": "my-custom-code-001",
                "quantity": 10,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["code"] == "my-custom-code-001"
        assert body["data"]["quantity"] == 10

    async def test_create_code_auto_generate(self, auth_client: AsyncClient) -> None:
        """验证不传 code 时自动生成"""
        resp = await auth_client.post(
            "/registration-codes",
            json={
                "quantity": 5,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert len(body["data"]["code"]) > 0
        assert body["data"]["quantity"] == 5

    async def test_create_code_duplicate(self, auth_client: AsyncClient) -> None:
        """验证重复注册码返回 400"""
        await auth_client.post(
            "/registration-codes",
            json={
                "code": "dup-reg-code",
                "quantity": 1,
            },
        )
        resp = await auth_client.post(
            "/registration-codes",
            json={
                "code": "dup-reg-code",
                "quantity": 1,
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == 5101  # CODE_DUPLICATE


class TestDeleteRegistrationCode:
    """DELETE /registration-codes/{code_id} — 删除注册码"""

    async def test_delete_code_success(self, auth_client: AsyncClient) -> None:
        """验证删除注册码成功"""
        create = await auth_client.post(
            "/registration-codes",
            json={
                "code": "to-delete-code",
                "quantity": 3,
            },
        )
        cid = create.json()["data"]["id"]

        resp = await auth_client.delete(f"/registration-codes/{cid}")
        assert resp.status_code == 200
        assert resp.json()["code"] == 0

    async def test_delete_code_not_found(self, auth_client: AsyncClient) -> None:
        """验证删除不存在的注册码返回 404"""
        resp = await auth_client.delete("/registration-codes/99999")
        assert resp.status_code == 404
