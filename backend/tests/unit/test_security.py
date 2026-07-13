#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_security.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 安全工具单元测试 (密码哈希/校验, JWT 签发/解析)

import jwt
import pytest

from app.utils.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


class TestPassword:
    """密码哈希与校验"""

    def test_hash_and_verify(self) -> None:
        """验证哈希后的密码能被正确校验"""
        password = "MySecureP@ss1"
        hashed = hash_password(password)
        assert hashed != password  # 不应存明文
        assert hashed.startswith("$2b$")  # bcrypt 前缀
        assert verify_password(password, hashed) is True

    def test_verify_wrong_password(self) -> None:
        """验证错误的密码返回 False"""
        hashed = hash_password("correct-password")
        assert verify_password("wrong-password", hashed) is False

    def test_verify_empty_password(self) -> None:
        """验证空密码不会造成异常"""
        hashed = hash_password("some-password")
        assert verify_password("", hashed) is False

    def test_same_password_different_hash(self) -> None:
        """验证相同密码每次哈希结果不同 (bcrypt 自带盐)"""
        password = "SamePass123"
        hash1 = hash_password(password)
        hash2 = hash_password(password)
        assert hash1 != hash2
        assert verify_password(password, hash1) is True
        assert verify_password(password, hash2) is True


class TestJWT:
    """JWT 签发与解析"""

    def test_create_and_decode(self) -> None:
        """验证 JWT 签发后能正确解析"""
        token = create_access_token(subject="42")
        payload = decode_access_token(token)
        assert payload["sub"] == "42"
        assert "iat" in payload
        assert "exp" in payload

    def test_decode_returns_extra_claims(self) -> None:
        """验证额外声明被包含在 payload 中"""
        token = create_access_token(subject="1", extra_claims={"role": "admin", "scope": "all"})
        payload = decode_access_token(token)
        assert payload["role"] == "admin"
        assert payload["scope"] == "all"

    def test_custom_expiry(self) -> None:
        """验证自定义过期时间 (1 分钟 = 短暂有效)"""
        token = create_access_token(subject="99", expires_minutes=1)
        payload = decode_access_token(token)
        assert payload["sub"] == "99"

    def test_expired_token_raises(self) -> None:
        """验证过期 token 抛出 ExpiredSignatureError"""
        token = create_access_token(subject="0", expires_minutes=-1)  # 立即过期
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_invalid_token_raises(self) -> None:
        """验证无效 token 抛出 PyJWTError"""
        with pytest.raises(jwt.PyJWTError):
            decode_access_token("not-a-valid-token")

    def test_tampered_token_raises(self) -> None:
        """验证被篡改的 token 抛出 PyJWTError"""
        token = create_access_token(subject="1")
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(jwt.PyJWTError):
            decode_access_token(tampered)
