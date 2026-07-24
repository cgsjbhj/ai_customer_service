#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_users.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 用户管理端点集成测试 (列表/编辑/禁用/删除/重置密码)

from httpx import AsyncClient

from app.core.constants import ErrorCode


class TestListUsers:
    """GET /users — 用户列表"""

    async def test_list_users_success(self, auth_client: AsyncClient) -> None:
        """验证已登录用户可获取用户列表"""
        resp = await auth_client.get("/users?page=1&page_size=20")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert isinstance(body["data"], list)
        assert "meta" in body
        assert body["meta"]["page"] == 1

    async def test_list_users_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证访问返回 401"""
        resp = await db_client.get("/users")
        assert resp.status_code == 401


class TestUpdateUser:
    """PATCH /users/{user_id} — 编辑用户"""

    async def test_update_user_email(self, auth_client: AsyncClient) -> None:
        """验证更新用户邮箱成功"""
        # 获取当前用户 id
        me = await auth_client.get("/me")
        uid = me.json()["data"]["id"]

        resp = await auth_client.patch(f"/users/{uid}", json={"email": "update@test.com"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["email"] == "update@test.com"

    async def test_update_user_not_found(self, auth_client: AsyncClient) -> None:
        """验证更新不存在的用户返回 404"""
        resp = await auth_client.patch("/users/99999", json={"email": "x@test.com"})
        assert resp.status_code == 404
        body = resp.json()
        assert body["code"] == ErrorCode.NOT_FOUND

    async def test_update_user_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证编辑返回 401"""
        resp = await db_client.patch("/users/1", json={"email": "x@test.com"})
        assert resp.status_code == 401


class TestSetUserActive:
    """PATCH /users/{user_id}/active — 切换启用状态"""

    async def test_set_active_success(self, admin_auth_client: AsyncClient, db_session) -> None:
        """验证切换启用状态成功"""
        from uuid import uuid4

        from app.models.registration_code import RegistrationCode

        reg_code = RegistrationCode(code=f"act-{uuid4().hex[:8]}", quantity=5)
        db_session.add(reg_code)
        await db_session.flush()

        reg_resp = await admin_auth_client.post(
            "/register",
            json={
                "username": f"act-user-{uuid4().hex[:6]}",
                "nickname": "目标用户",
                "password": "Pass@123456",
                "registration_code": reg_code.code,
            },
        )
        assert reg_resp.status_code == 200
        uid = reg_resp.json()["data"]["id"]

        # 用管理员禁用普通用户
        resp = await admin_auth_client.patch(f"/users/{uid}/active", params={"is_active": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["is_active"] is False

    async def test_set_active_not_found(self, auth_client: AsyncClient) -> None:
        """验证操作不存在的用户返回 404"""
        resp = await auth_client.patch("/users/99999/active", params={"is_active": True})
        assert resp.status_code == 404


class TestDeleteUser:
    """DELETE /users/{user_id} — 删除用户"""

    async def test_delete_user_success(self, auth_client: AsyncClient) -> None:
        """验证删除用户成功"""
        me = await auth_client.get("/me")
        uid = me.json()["data"]["id"]

        resp = await auth_client.delete(f"/users/{uid}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["id"] == uid

        # 验证被删用户无法登录
        login_resp = await auth_client.post(
            "/login",
            json={
                "username": "testuser",
                "password": "Test@123456",
            },
        )
        assert login_resp.status_code == 401

    async def test_delete_user_not_found(self, auth_client: AsyncClient) -> None:
        """验证删除不存在的用户返回 404"""
        resp = await auth_client.delete("/users/99999")
        assert resp.status_code == 404


class TestResetPassword:
    """POST /users/{user_id}/reset-password — 管理员重置密码"""

    async def test_reset_password_by_admin(self, admin_auth_client: AsyncClient, db_session) -> None:
        """验证管理员可重置其他用户密码"""
        from uuid import uuid4

        from app.models.registration_code import RegistrationCode

        reg_code = RegistrationCode(code=f"rst-pwd-{uuid4().hex[:8]}", quantity=5)
        db_session.add(reg_code)
        await db_session.flush()

        target_name = f"target-{uuid4().hex[:6]}"
        reg_resp = await admin_auth_client.post(
            "/register",
            json={
                "username": target_name,
                "nickname": "目标用户",
                "password": "OrigPass123",
                "registration_code": reg_code.code,
            },
        )
        assert reg_resp.status_code == 200
        target_uid = reg_resp.json()["data"]["id"]

        resp = await admin_auth_client.post(
            f"/users/{target_uid}/reset-password",
            json={
                "new_password": "AdminReset123",
                "confirm_password": "AdminReset123",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0

        # 用新密码验证可登录
        login_resp = await admin_auth_client.post(
            "/login",
            json={
                "username": target_name,
                "password": "AdminReset123",
            },
        )
        assert login_resp.status_code == 200

    async def test_reset_password_non_admin(self, auth_client: AsyncClient) -> None:
        """验证非管理员重置其他用户密码返回 403"""
        resp = await auth_client.post(
            "/users/1/reset-password",
            json={
                "new_password": "NewPass123",
                "confirm_password": "NewPass123",
            },
        )
        assert resp.status_code == 403

    async def test_reset_password_mismatch(self, admin_auth_client: AsyncClient, db_session) -> None:
        """验证两次密码不一致返回 400"""
        from uuid import uuid4

        from app.models.registration_code import RegistrationCode

        reg_code = RegistrationCode(code=f"msm-{uuid4().hex[:8]}", quantity=5)
        db_session.add(reg_code)
        await db_session.flush()

        reg_resp = await admin_auth_client.post(
            "/register",
            json={
                "username": f"msm-user-{uuid4().hex[:6]}",
                "nickname": "目标",
                "password": "Pass123456",
                "registration_code": reg_code.code,
            },
        )
        assert reg_resp.status_code == 200
        target_uid = reg_resp.json()["data"]["id"]

        resp = await admin_auth_client.post(
            f"/users/{target_uid}/reset-password",
            json={
                "new_password": "NewPass123",
                "confirm_password": "Different456",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.PASSWORD_MISMATCH
