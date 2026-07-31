#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_token_cache.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 企微 access_token 内存缓存（按 corpid+secret 单例；过期前 5 分钟主动刷新）

import asyncio
import time
from typing import Dict, Optional, Tuple

from app.utils import wecom_api_client

# 进程级缓存：key = (corpid, secret) → (access_token, expire_at)
_cache: Dict[Tuple[str, str], Tuple[str, float]] = {}
_locks: Dict[Tuple[str, str], asyncio.Lock] = {}


def _get_lock(key: Tuple[str, str]) -> asyncio.Lock:
    """每个 (corpid, secret) 一把锁，防并发刷新。"""
    if key not in _locks:
        _locks[key] = asyncio.Lock()
    return _locks[key]


async def get_access_token(corpid: str, secret: str) -> str:
    """
    获取（必要时刷新）企微 access_token，按 corpid+secret 单例缓存。
    过期前 5 分钟主动刷新；并发刷新由锁串行化。
    :param corpid: 企业 corpid
    :param secret: 应用 secret
    :return: access_token
    :rtype: str
    :raises RuntimeError: 获取失败（errcode 非 0）
    """
    key = (corpid, secret)
    now = time.time()
    cached = _cache.get(key)
    if cached and cached[1] - now > 300:
        return cached[0]
    async with _get_lock(key):
        cached = _cache.get(key)
        if cached and cached[1] - now > 300:
            return cached[0]
        resp = await wecom_api_client.get_token(corpid, secret)
        if resp.get("errcode", 0) != 0:
            raise RuntimeError(f"企微获取 access_token 失败: {resp.get('errmsg')} (errcode={resp.get('errcode')})")
        token = resp["access_token"]
        expire_at = now + int(resp.get("expires_in", 7200))
        _cache[key] = (token, expire_at)
        return token


def invalidate(corpid: Optional[str] = None, secret: Optional[str] = None) -> None:
    """使缓存失效（出错时强制下次重取）。None 表示清空全部。"""
    if corpid is None or secret is None:
        _cache.clear()
    else:
        _cache.pop((corpid, secret), None)
