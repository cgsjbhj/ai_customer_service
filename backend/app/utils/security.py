#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: security.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 密码哈希与 JWT 工具 (签发/解析 access_token, 复用 settings 安全配置)

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union
from uuid import uuid4

import jwt
from passlib.context import CryptContext

from app.core.config import settings

__all__ = [
    "hash_password",
    "verify_password",
    "create_access_token",
    "decode_access_token",
    "create_refresh_token",
    "decode_refresh_token",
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
    device_id: str,
    extra_claims: Optional[Dict[str, Any]] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """
    签发 JWT access_token, 复用 settings.SECRET_KEY / JWT_ALGORITHM / ACCESS_TOKEN_EXPIRE_MINUTES
    携带 type="access" 与 device_id claim, 供 get_current_user 做 type 防混用与会话校验 (D2/D5)
    :param subject: 令牌主体, 通常为用户 id (字符串形式), 写入 "sub" claim
    :type subject: str
    :param device_id: 设备标识, 写入 "device_id" claim, 会话生命周期内保持不变
    :type device_id: str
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
        "type": "access",
        "device_id": device_id,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    subject: str,
    device_id: str,
    session_created_at: Union[datetime, int],
    jti: Optional[str] = None,
) -> str:
    """
    签发 JWT refresh_token, 携带 type="refresh"/jti/device_id/session_created_at,
    exp = session_created_at + REFRESH_TOKEN_EXPIRE_DAYS (绝对超时, 轮换不延长, D4)
    :param subject: 令牌主体, 通常为用户 id (字符串形式), 写入 "sub" claim
    :type subject: str
    :param device_id: 设备标识, 写入 "device_id" claim
    :type device_id: str
    :param session_created_at: 会话创建时刻, 序列化为 unix 时间戳(秒)写入 claim,
        同时决定 exp 绝对超时; 支持 datetime (naive 视为 UTC) 或 unix 时间戳(秒)整数
    :type session_created_at: Union[datetime, int]
    :param jti: JWT ID, None 时自动 uuid4 生成; 宽限复用 active_jti 重签时传入固定 jti
    :type jti: Optional[str]
    :return: 编码后的 JWT 字符串
    :rtype: str
    """
    now = datetime.now(timezone.utc)
    if isinstance(session_created_at, (int, float)):
        session_dt = datetime.fromtimestamp(int(session_created_at), tz=timezone.utc)
        session_ts = int(session_created_at)
    elif isinstance(session_created_at, datetime):
        if session_created_at.tzinfo is None:
            session_dt = session_created_at.replace(tzinfo=timezone.utc)
        else:
            session_dt = session_created_at.astimezone(timezone.utc)
        session_ts = int(session_dt.timestamp())
    else:
        raise TypeError(f"session_created_at 必须是 datetime 或 unix 时间戳, 当前: {type(session_created_at)}")
    payload: Dict[str, Any] = {
        "sub": subject,
        "type": "refresh",
        "jti": jti if jti is not None else str(uuid4()),
        "device_id": device_id,
        "session_created_at": session_ts,
        "iat": now,
        "exp": session_dt + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    }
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


def decode_refresh_token(token: str) -> Dict[str, Any]:
    """
    解析并校验 JWT refresh_token (含 exp 过期校验), 解码逻辑与 decode_access_token 相同
    :param token: JWT 字符串
    :type token: str
    :return: 解码后的 claims 字典 (含 sub/type/jti/device_id/session_created_at/exp 等)
    :rtype: Dict[str, Any]
    :raises jwt.ExpiredSignatureError: token 已过期
    :raises jwt.PyJWTError: token 无效 (签名错误/格式错误等)
    """
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
