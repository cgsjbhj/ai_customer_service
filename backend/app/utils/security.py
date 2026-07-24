#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: security.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 密码哈希与 JWT 工具 (签发/解析 access_token, 复用 settings 安全配置)

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from passlib.context import CryptContext

from app.core.config import settings

__all__ = [
    "hash_password",
    "verify_password",
    "create_access_token",
    "decode_access_token",
]

# 密码哈希上下文: 当前使用 bcrypt, deprecated="auto" 允许后续平滑升级哈希算法
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """
    生成密码的 bcrypt 哈希
    :param password: 明文密码
    :type password: str
    :return: 哈希后的密码字符串 (含算法/盐/轮数, 可直接入库)
    :rtype: str
    """
    return _pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """
    校验明文密码与哈希是否匹配
    :param password: 明文密码
    :type password: str
    :param hashed: 已哈希的密码 (通常取自数据库)
    :type hashed: str
    :return: 匹配返回 True, 否则 False
    :rtype: bool
    """
    return _pwd_context.verify(password, hashed)


def create_access_token(
    subject: str,
    extra_claims: Optional[Dict[str, Any]] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """
    签发 JWT access_token, 复用 settings.SECRET_KEY / JWT_ALGORITHM / ACCESS_TOKEN_EXPIRE_MINUTES
    :param subject: 令牌主体, 通常为用户 id (字符串形式), 写入 "sub" claim
    :type subject: str
    :param extra_claims: 额外自定义声明, 默认为 None
    :type extra_claims: Optional[Dict[str, Any]]
    :param expires_minutes: 自定义过期分钟数, None 表示复用 settings.ACCESS_TOKEN_EXPIRE_MINUTES
    :type expires_minutes: Optional[int]
    :return: 编码后的 JWT 字符串
    :rtype: str
    """
    now = datetime.now(timezone.utc)
    minutes = expires_minutes if expires_minutes is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    payload: Dict[str, Any] = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    解析并校验 JWT access_token (含 exp 过期校验)
    :param token: JWT 字符串
    :type token: str
    :return: 解码后的 claims 字典 (含 sub/iat/exp 等)
    :rtype: Dict[str, Any]
    :raises jwt.ExpiredSignatureError: token 已过期
    :raises jwt.PyJWTError: token 无效 (签名错误/格式错误等)
    """
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
