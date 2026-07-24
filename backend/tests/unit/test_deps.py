#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_deps.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 依赖注入单元测试 (get_current_user/require_admin 各异常分支)


import jwt
from httpx import AsyncClient

from app.core.config import settings
from app.utils.security import create_access_token


class TestGetCurrentUser:
    """get_current_user — 当前用户依赖的 6 个异常分支"""

    async def test_no_token(self, db_client: AsyncClient) -> None:
        """验证缺失 token 返回 401"""
        resp = await db_client.get("/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == 1002  # UNAUTHORIZED

    async def test_expired_token(self, db_client: AsyncClient) -> None:
        """验证过期 token 返回 401"""
        expired_payload = {
            "sub": "1",
            "exp": 100,  # 1970-01-01, 早就过期
            "iat": 1,
        }
        token = jwt.encode(expired_payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        db_client.headers["Authorization"] = f"Bearer {token}"
        resp = await db_client.get("/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == 1002

    async def test_invalid_signature(self, db_client: AsyncClient) -> None:
        """验证无效签名 token 返回 401"""
        # 用错误密钥签发
        token = jwt.encode({"sub": "1"}, "wrong-secret", algorithm=settings.JWT_ALGORITHM)
        db_client.headers["Authorization"] = f"Bearer {token}"
        resp = await db_client.get("/me")
        assert resp.status_code == 401

    async def test_non_numeric_sub(self, db_client: AsyncClient, db_session) -> None:
        """验证 sub 非数字返回 401"""
        from app.models.registration_code import RegistrationCode

        code = RegistrationCode(code="non-num-sub-code", quantity=5)
        db_session.add(code)
        await db_session.flush()

        # 注册一个用户, 然后构造 token 篡改 sub
        reg_resp = await db_client.post(
            "/register",
            json={
                "username": "nonnumuser",
                "nickname": "非数字sub",
                "password": "Pass@123456",
                "registration_code": "non-num-sub-code",
            },
        )
        assert reg_resp.status_code == 200

        # 用合法密钥签发但不合法 sub
        token = create_access_token(subject="not-a-number")
        db_client.headers["Authorization"] = f"Bearer {token}"
        resp = await db_client.get("/me")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == 1002

    async def test_user_not_found(self, db_client: AsyncClient, db_session) -> None:
        """验证用户不存在返回 401"""
        from app.models.registration_code import RegistrationCode

        code = RegistrationCode(code="not-found-code", quantity=5)
        db_session.add(code)
        await db_session.flush()

        reg_resp = await db_client.post(
            "/register",
            json={
                "username": "founduser",
                "nickname": "将被删除",
                "password": "Pass@123456",
                "registration_code": "not-found-code",
            },
        )
        uid = reg_resp.json()["data"]["id"]

        # 签发合法 token
        token = create_access_token(subject=str(uid))
        db_client.headers["Authorization"] = f"Bearer {token}"

        # 从 DB 删除用户 (绕过逻辑删除直接用原始 delete)
        from sqlalchemy import delete

        from app.models.user import User

        await db_session.execute(delete(User).where(User.id == uid))
        await db_session.commit()

        resp = await db_client.get("/me")
        assert resp.status_code == 401

    async def test_user_disabled(self, auth_client: AsyncClient, db_session) -> None:
        """验证已禁用用户返回 403"""
        from app.repositories.user import UserRepository

        repo = UserRepository(db_session)
        user = await repo.get_by_username("testuser")
        user.is_active = False
        await db_session.flush()

        resp = await auth_client.get("/me")
        assert resp.status_code == 403


class TestRequireAdmin:
    """require_admin — 管理员依赖"""

    async def test_non_admin_forbidden(self, auth_client: AsyncClient) -> None:
        """验证非管理员访问管理端点返回 403"""
        # reset-password 有 require_admin 依赖
        resp = await auth_client.post(
            "/users/1/reset-password",
            json={
                "new_password": "AdminPass123",
                "confirm_password": "AdminPass123",
            },
        )
        assert resp.status_code == 403
        body = resp.json()
        assert body["code"] == 1003  # FORBIDDEN


class TestExtractBearerToken:
    """_extract_bearer_token — 辅助函数"""

    def test_valid_token(self) -> None:
        from app.api.deps import _extract_bearer_token

        result = _extract_bearer_token("Bearer my-token-123")
        assert result == "my-token-123"

    def test_no_header(self) -> None:
        from app.api.deps import _extract_bearer_token

        assert _extract_bearer_token(None) is None
        assert _extract_bearer_token("") is None

    def test_malformed_header(self) -> None:
        from app.api.deps import _extract_bearer_token

        assert _extract_bearer_token("NotBearer token") is None
        assert _extract_bearer_token("Bearer") is None  # 只有 Bearer 没有 token
