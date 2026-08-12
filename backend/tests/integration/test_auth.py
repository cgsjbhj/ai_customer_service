#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_auth.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 认证端点集成测试 (注册/登录/当前用户/改密)

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

from app.core.constants import ErrorCode
from app.utils.security import (
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
)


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
        """验证登录成功返回双 token + 设备标识 + 用户"""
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
        data = body["data"]
        assert "access_token" in data
        assert "refresh_token" in data
        assert "device_id" in data
        assert data["token_type"] == "bearer"
        assert data["user"]["username"] == "testuser"
        # access 携带 type=access + device_id; refresh 携带 type=refresh + jti + device_id
        access_payload = decode_access_token(data["access_token"])
        assert access_payload["type"] == "access"
        assert access_payload["device_id"] == data["device_id"]
        refresh_payload = decode_refresh_token(data["refresh_token"])
        assert refresh_payload["type"] == "refresh"
        assert refresh_payload["device_id"] == data["device_id"]
        assert "jti" in refresh_payload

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

    async def test_change_password_succeeds_even_if_revoke_fails(self, auth_client: AsyncClient) -> None:
        """验证改密后吊销会话失败不影响改密成功 (m3: try/except 兜底)"""
        with patch(
            "app.api.endpoints.auth.TokenService.revoke_user",
            AsyncMock(side_effect=Exception("redis down")),
        ):
            resp = await auth_client.post(
                "/change-password",
                json={
                    "old_password": "Test@123456",
                    "new_password": "Another@789",
                    "confirm_password": "Another@789",
                },
            )
        assert resp.status_code == 200
        assert resp.json()["code"] == 0

    async def test_change_password_revokes_all_devices(self, auth_client: AsyncClient) -> None:
        """验证改密成功后吊销该用户全部设备会话 -> 当前 access 立即失效 (401)"""
        resp = await auth_client.post(
            "/change-password",
            json={
                "old_password": "Test@123456",
                "new_password": "NewPass@789",
                "confirm_password": "NewPass@789",
            },
        )
        assert resp.status_code == 200
        # 改密吊销全部设备 -> 会话校验失败
        me = await auth_client.get("/me")
        assert me.status_code == 401


class TestRefresh:
    """POST /auth/refresh — 轮换 + 60s 宽限"""

    @staticmethod
    async def _login(
        db_client: AsyncClient,
        db_session,
        username: str = "refreshuser",
        code: str = "refresh-code",
    ) -> dict:
        """注册并登录, 返回 data (双 token + device_id)"""
        from app.models.registration_code import RegistrationCode

        reg_code = RegistrationCode(code=code, quantity=5)
        db_session.add(reg_code)
        await db_session.flush()

        reg_resp = await db_client.post(
            "/register",
            json={
                "username": username,
                "nickname": "刷新用户",
                "password": "Pass@123456",
                "registration_code": code,
            },
        )
        assert reg_resp.status_code == 200, f"注册失败: {reg_resp.text}"
        login_resp = await db_client.post(
            "/login",
            json={
                "username": username,
                "password": "Pass@123456",
            },
        )
        assert login_resp.status_code == 200, f"登录失败: {login_resp.text}"
        return login_resp.json()["data"]

    async def test_refresh_active_hit_rotates(self, db_client: AsyncClient, db_session) -> None:
        """验证 active 命中 -> 签发新 access + 新 refresh, device_id 不变"""
        data = await self._login(db_client, db_session)
        refresh1 = data["refresh_token"]
        device_id = data["device_id"]

        resp = await db_client.post("/refresh", json={"refresh_token": refresh1})
        assert resp.status_code == 200
        body = resp.json()["data"]
        assert body["access_token"]
        assert body["refresh_token"]
        assert decode_access_token(body["access_token"])["device_id"] == device_id
        # 轮换: 新 refresh 的 jti != 旧 refresh 的 jti
        assert decode_refresh_token(body["refresh_token"])["jti"] != decode_refresh_token(refresh1)["jti"]

    async def test_refresh_grace_hit_reuses_active_jti(self, db_client: AsyncClient, db_session) -> None:
        """验证旧 refresh 在宽限期内命中 -> 复用 active refresh, 不增发新 jti"""
        data = await self._login(db_client, db_session)
        refresh1 = data["refresh_token"]

        # 第一次轮换
        r1 = await db_client.post("/refresh", json={"refresh_token": refresh1})
        assert r1.status_code == 200
        refresh2 = r1.json()["data"]["refresh_token"]
        jti2 = decode_refresh_token(refresh2)["jti"]

        # 旧 refresh (jti1) 处于 60s 宽限 -> 复用 active_jti=jti2, 不增发
        r2 = await db_client.post("/refresh", json={"refresh_token": refresh1})
        assert r2.status_code == 200
        body2 = r2.json()["data"]
        jti2_reuse = decode_refresh_token(body2["refresh_token"])["jti"]
        assert jti2_reuse == jti2

    async def test_refresh_invalid_token_rejected(self, db_client: AsyncClient, db_session) -> None:
        """验证无效 refresh_token 返回 401"""
        resp = await db_client.post("/refresh", json={"refresh_token": "not-a-valid-token"})
        assert resp.status_code == 401

    async def test_refresh_rejects_access_token(self, db_client: AsyncClient, db_session) -> None:
        """验证用 access_token 调 /auth/refresh 返回 401 (D5 type 防混用)"""
        data = await self._login(db_client, db_session)
        resp = await db_client.post("/refresh", json={"refresh_token": data["access_token"]})
        assert resp.status_code == 401

    async def test_refresh_absolute_timeout_rejected(self, db_client: AsyncClient, db_session) -> None:
        """验证绝对超时 (session_created_at + 7d 已过) -> 401"""
        old = datetime.now(timezone.utc) - timedelta(days=8)
        refresh = create_refresh_token(subject="1", device_id="dev-old", session_created_at=old)
        resp = await db_client.post("/refresh", json={"refresh_token": refresh})
        assert resp.status_code == 401


class TestLogout:
    """POST /auth/logout — 吊销当前设备会话"""

    async def test_logout_revokes_device_session(self, db_client: AsyncClient, db_session) -> None:
        """验证登出吊销当前设备 -> access 被会话校验拒绝, refresh 立即失效"""
        data = await TestRefresh._login(db_client, db_session, username="logoutuser", code="logout-code")
        db_client.headers["Authorization"] = f"Bearer {data['access_token']}"

        # 登出前 /me 正常
        me_before = await db_client.get("/me")
        assert me_before.status_code == 200

        resp = await db_client.post("/logout")
        assert resp.status_code == 200
        assert resp.json()["data"]["device_id"] == data["device_id"]

        # access 会话校验失败 -> 401
        me_after = await db_client.get("/me")
        assert me_after.status_code == 401
        # refresh 失效 -> 401
        refresh_resp = await db_client.post("/refresh", json={"refresh_token": data["refresh_token"]})
        assert refresh_resp.status_code == 401

    async def test_logout_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证登出返回 401"""
        resp = await db_client.post("/logout")
        assert resp.status_code == 401
