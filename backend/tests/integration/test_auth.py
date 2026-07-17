#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_auth.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 认证端点集成测试 (注册/登录/当前用户/改密)

from httpx import AsyncClient

from app.core.constants import ErrorCode


class TestRegister:
    """POST /register — 注册"""

    async def test_register_success(self, db_client: AsyncClient, db_session) -> None:
        """验证注册成功返回用户信息"""
        from app.models.registration_code import RegistrationCode

        code = RegistrationCode(code="reg-test-code", quantity=5)
        db_session.add(code)
        await db_session.flush()

        resp = await db_client.post(
            "/register",
            json={
                "username": "newuser",
                "nickname": "新用户",
                "password": "Pass@123456",
                "registration_code": "reg-test-code",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["username"] == "newuser"
        assert body["data"]["nickname"] == "新用户"
        # 敏感字段不应暴露
        assert "password_hash" not in body["data"]
        assert "password" not in body["data"]

    async def test_register_invalid_code(self, db_client: AsyncClient) -> None:
        """验证无效注册码返回 400"""
        resp = await db_client.post(
            "/register",
            json={
                "username": "badcodeuser",
                "nickname": "坏码用户",
                "password": "Pass@123456",
                "registration_code": "non-existent-code",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.REGISTRATION_CODE_INVALID

    async def test_register_exhausted_code(self, db_client: AsyncClient, db_session) -> None:
        """验证已耗尽注册码返回 400"""
        from app.models.registration_code import RegistrationCode

        code = RegistrationCode(code="exhausted-code", quantity=0)
        db_session.add(code)
        await db_session.flush()

        resp = await db_client.post(
            "/register",
            json={
                "username": "exhausted_user",
                "nickname": "耗尽",
                "password": "Pass@123456",
                "registration_code": "exhausted-code",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.REGISTRATION_CODE_USED

    async def test_register_duplicate_username(self, auth_client: AsyncClient, db_session) -> None:
        """验证重复用户名返回 400"""
        from app.models.registration_code import RegistrationCode

        code = RegistrationCode(code="another-code", quantity=5)
        db_session.add(code)
        await db_session.flush()

        resp = await auth_client.post(
            "/register",
            json={
                "username": "testuser",  # auth_client 已注册此用户
                "nickname": "重复用户",
                "password": "Pass@123456",
                "registration_code": "another-code",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.USERNAME_ALREADY_EXISTS

    async def test_register_validation_error(self, db_client: AsyncClient) -> None:
        """验证参数校验失败返回 422"""
        resp = await db_client.post(
            "/register",
            json={
                "username": "",
                "nickname": "短",
                "password": "123",  # 少于 6 位
                "registration_code": "x",
            },
        )
        assert resp.status_code == 422
        body = resp.json()
        assert body["code"] == ErrorCode.INVALID_REQUEST


class TestLogin:
    """POST /login — 登录"""

    async def test_login_success(self, auth_client: AsyncClient) -> None:
        """验证登录成功返回 token + 用户"""
        # auth_client fixture 已创建用户, 用相同凭证再次登录
        resp = await auth_client.post(
            "/login",
            json={
                "username": "testuser",
                "password": "Test@123456",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert "access_token" in body["data"]
        assert body["data"]["token_type"] == "bearer"
        assert body["data"]["user"]["username"] == "testuser"

    async def test_login_wrong_password(self, db_client: AsyncClient) -> None:
        """验证密码错误返回 401"""
        resp = await db_client.post(
            "/login",
            json={
                "username": "testuser",
                "password": "wrong-password",
            },
        )
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == ErrorCode.INVALID_CREDENTIALS

    async def test_login_nonexistent_user(self, db_client: AsyncClient) -> None:
        """验证不存在的用户返回 401"""
        resp = await db_client.post(
            "/login",
            json={
                "username": "nonexistent",
                "password": "Pass@123456",
            },
        )
        assert resp.status_code == 401

    async def test_login_disabled_account(self, auth_client: AsyncClient, db_session) -> None:
        """验证禁用账号登录返回 403"""
        from app.repositories.user import UserRepository

        repo = UserRepository(db_session)
        user = await repo.get_by_username("testuser")
        assert user is not None
        user.is_active = False
        await db_session.flush()

        resp = await auth_client.post(
            "/login",
            json={
                "username": "testuser",
                "password": "Test@123456",
            },
        )
        assert resp.status_code == 403
        body = resp.json()
        assert body["code"] == ErrorCode.ACCOUNT_DISABLED


class TestMe:
    """GET /me — 当前用户"""

    async def test_me_success(self, auth_client: AsyncClient) -> None:
        """验证已登录用户获取自身信息成功"""
        resp = await auth_client.get("/me")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["username"] == "testuser"
        assert "id" in body["data"]

    async def test_me_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证访问 /me 返回 401"""
        resp = await db_client.get("/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == ErrorCode.UNAUTHORIZED

    async def test_me_invalid_token(self, db_client: AsyncClient) -> None:
        """验证无效 token 返回 401"""
        db_client.headers["Authorization"] = "Bearer invalid-token"
        resp = await db_client.get("/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == ErrorCode.UNAUTHORIZED


class TestChangePassword:
    """POST /change-password — 修改密码"""

    async def test_change_password_success(self, auth_client: AsyncClient) -> None:
        """验证改密成功"""
        resp = await auth_client.post(
            "/change-password",
            json={
                "old_password": "Test@123456",
                "new_password": "NewPass@789",
                "confirm_password": "NewPass@789",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0

        # 用新密码登录验证
        login_resp = await auth_client.post(
            "/login",
            json={
                "username": "testuser",
                "password": "NewPass@789",
            },
        )
        assert login_resp.status_code == 200

    async def test_change_password_wrong_old(self, auth_client: AsyncClient) -> None:
        """验证旧密码错误返回 400"""
        resp = await auth_client.post(
            "/change-password",
            json={
                "old_password": "wrong-old",
                "new_password": "NewPass@789",
                "confirm_password": "NewPass@789",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.OLD_PASSWORD_INCORRECT

    async def test_change_password_mismatch(self, auth_client: AsyncClient) -> None:
        """验证两次密码不一致返回 400"""
        resp = await auth_client.post(
            "/change-password",
            json={
                "old_password": "Test@123456",
                "new_password": "NewPass@789",
                "confirm_password": "Different789",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == ErrorCode.PASSWORD_MISMATCH

    async def test_change_password_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证改密返回 401"""
        resp = await db_client.post(
            "/change-password",
            json={
                "old_password": "x",
                "new_password": "y",
                "confirm_password": "y",
            },
        )
        assert resp.status_code == 401
