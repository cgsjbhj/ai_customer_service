#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: token_service.py
# @Author: 金松
# @Date: 2026/8/5
# @Desc: Redis 会话服务 — 双 token 刷新会话管理 (D3 加盐 key / D4 轮换+60s 宽限 / D8 吊销索引)

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional
from uuid import uuid4

from redis.exceptions import WatchError

from app.core.config import settings
from app.core.redis import RedisClient

__all__ = [
    "TokenService",
    "RotateResult",
    "REFRESH_SESSION_PREFIX",
    "USER_DEVICES_PREFIX",
]

# Redis key 前缀 (D3/D8): 与现有 key 隔离, 无需迁移
REFRESH_SESSION_PREFIX = "auth:refresh:"
USER_DEVICES_PREFIX = "auth:user_devices:"

# 7 天绝对超时换算为秒
_DAY_SECONDS = 24 * 60 * 60

# 宽限槽位上限: 60s 内连续轮换最多保留 5 个旧 jti (防列表无限膨胀)
_MAX_GRACE_SLOTS = 5


@dataclass
class RotateResult:
    """
    verify_and_rotate 判定结果
    :ivar action: "rotate"(active 命中已轮换) | "reuse"(宽限命中复用 active) | "invalid"
    :ivar new_jti: rotate 时新签发的 active jti
    :ivar active_jti: reuse 时当前 active jti (宽限命中不增发)
    :ivar session_created_at: 会话创建时刻 (unix 秒, 轮换不延长绝对超时)
    """

    action: str
    new_jti: Optional[str] = None
    active_jti: Optional[str] = None
    session_created_at: Optional[int] = None


class TokenService:
    """
    Redis 会话服务: 登录建会话 + 刷新轮换/宽限 + 吊销 (按设备/按用户)

    key/value 设计 (D3):
      key   = auth:refresh:{H}, H = HMAC-SHA256(REFRESH_KEY_SALT, "{user_id}:{device_id}").hexdigest()
      value = {active_jti, grace: [{"jti", "until(unix秒)"}, ...] (最多 5 槽), session_created_at(unix秒)}
      TTL   = session_created_at + REFRESH_TOKEN_EXPIRE_DAYS 的剩余秒数 (绝对超时, 轮换不延长)
    设备索引 (D8): auth:user_devices:{user_id} = Set<device_id>
    """

    def __init__(self, redis: RedisClient) -> None:
        """
        :param redis: RedisClient 实例
        :type redis: RedisClient
        """
        self.redis = redis

    @staticmethod
    def _session_key(user_id: int, device_id: str) -> str:
        """
        计算会话 key (HMAC-SHA256 加盐, 防 Redis dump 泄露后按自增 user_id 枚举反查)
        :param user_id: 用户 id
        :type user_id: int
        :param device_id: 设备标识
        :type device_id: str
        :return: 加盐哈希后的 Redis key
        :rtype: str
        """
        raw = f"{user_id}:{device_id}".encode("utf-8")
        digest = hmac.new(settings.REFRESH_KEY_SALT.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return f"{REFRESH_SESSION_PREFIX}{digest}"

    @staticmethod
    def _device_index_key(user_id: int) -> str:
        """
        计算设备索引 key (按用户吊销时遍历用)
        :param user_id: 用户 id
        :type user_id: int
        :return: 设备索引 Redis key
        :rtype: str
        """
        return f"{USER_DEVICES_PREFIX}{user_id}"

    def _absolute_ttl(self, session_created_at: int) -> int:
        """
        计算会话 key 剩余 TTL (绝对超时, 轮换不延长): session_created_at + 7d - now
        :param session_created_at: 会话创建时刻 (unix 秒)
        :type session_created_at: int
        :return: 剩余秒数, 下限 1 秒
        :rtype: int
        """
        now = int(time.time())
        expire_ts = int(session_created_at) + settings.REFRESH_TOKEN_EXPIRE_DAYS * _DAY_SECONDS
        return max(expire_ts - now, 1)

    async def store_session(
        self,
        user_id: int,
        device_id: str,
        jti: str,
        session_created_at: int,
    ) -> None:
        """
        登录时写入会话并 SADD 设备索引
        :param user_id: 用户 id
        :type user_id: int
        :param device_id: 设备标识
        :type device_id: str
        :param jti: refresh_token 的 jti (作为 active_jti)
        :type jti: str
        :param session_created_at: 会话创建时刻 (unix 秒)
        :type session_created_at: int
        :return: None
        :rtype: None
        """
        value: Dict[str, Any] = {
            "active_jti": jti,
            "grace": [],
            "session_created_at": int(session_created_at),
        }
        conn = await self.redis.get_conn()
        await conn.set(
            self._session_key(user_id, device_id),
            json.dumps(value),
            ex=self._absolute_ttl(session_created_at),
        )
        await conn.sadd(self._device_index_key(user_id), device_id)

    async def session_exists(self, user_id: int, device_id: str) -> bool:
        """
        校验会话 key 是否存在 (get_current_user 会话校验用)
        :param user_id: 用户 id
        :type user_id: int
        :param device_id: 设备标识
        :type device_id: str
        :return: 会话存在返回 True, 否则 False
        :rtype: bool
        """
        conn = await self.redis.get_conn()
        return bool(await conn.exists(self._session_key(user_id, device_id)))

    async def verify_and_rotate(self, user_id: int, device_id: str, jti: str) -> RotateResult:
        """
        校验 refresh jti 并轮换 (WATCH/MULTI 保证「读+判定+写回」原子, 防并发双重轮换)

        分支:
          active_jti == jti    -> 轮换: 新 jti 成为 active, 旧 jti 追加进 60s 宽限槽位 (最多 5 槽)
          jti 命中某宽限槽且未超时 -> 宽限复用: 不增发 jti, 返回当前 active_jti
          其他                 -> invalid

        :param user_id: 用户 id
        :type user_id: int
        :param device_id: 设备标识
        :type device_id: str
        :param jti: 请求携带的 refresh jti
        :type jti: str
        :return: 判定结果 (rotate/reuse/invalid)
        :rtype: RotateResult
        """
        key = self._session_key(user_id, device_id)
        conn = await self.redis.get_conn()
        pipe = conn.pipeline(transaction=True)
        # 重试上限 5 次防活锁: 极端并发下持续 WatchError 也必收敛 (不无限循环)
        for _ in range(5):
            try:
                await pipe.watch(key)
                raw = await pipe.get(key)
                if raw is None:
                    await pipe.reset()
                    return RotateResult(action="invalid")
                value = json.loads(raw)
                now = int(time.time())
                # 先清理已超时宽限槽位, 防止列表无限膨胀与失效 jti 残留
                grace_slots = [slot for slot in value.get("grace", []) if now < int(slot["until"])]
                if value["active_jti"] == jti:
                    new_jti = str(uuid4())
                    grace_slots.append(
                        {
                            "jti": value["active_jti"],
                            "until": now + settings.REFRESH_GRACE_SECONDS,
                        }
                    )
                    value["grace"] = grace_slots[-_MAX_GRACE_SLOTS:]
                    value["active_jti"] = new_jti
                    pipe.multi()
                    pipe.set(
                        key,
                        json.dumps(value),
                        ex=self._absolute_ttl(value["session_created_at"]),
                    )
                    await pipe.execute()
                    return RotateResult(
                        action="rotate",
                        new_jti=new_jti,
                        session_created_at=value["session_created_at"],
                    )
                for slot in grace_slots:
                    if slot["jti"] == jti and now < int(slot["until"]):
                        await pipe.reset()
                        return RotateResult(
                            action="reuse",
                            active_jti=value["active_jti"],
                            session_created_at=value["session_created_at"],
                        )
                await pipe.reset()
                return RotateResult(action="invalid")
            except WatchError:
                # 并发写冲突: 他方已轮换, 重读重判 (宽限命中会走 reuse, 而非 invalid)
                await pipe.reset()
                continue
        return RotateResult(action="invalid")

    async def revoke_device(self, user_id: int, device_id: str) -> None:
        """
        按设备吊销会话 (删除对应 auth:refresh:{H})
        :param user_id: 用户 id
        :type user_id: int
        :param device_id: 设备标识
        :type device_id: str
        :return: None
        :rtype: None
        """
        conn = await self.redis.get_conn()
        await conn.delete(self._session_key(user_id, device_id))

    async def revoke_user(self, user_id: int) -> None:
        """
        按用户吊销全部设备会话 (遍历 auth:user_devices:{user_id} 算 H 删 key)
        :param user_id: 用户 id
        :type user_id: int
        :return: None
        :rtype: None
        """
        conn = await self.redis.get_conn()
        index_key = self._device_index_key(user_id)
        devices = await conn.smembers(index_key)
        keys = [self._session_key(user_id, str(device)) for device in devices]
        keys.append(index_key)
        if keys:
            await conn.delete(*keys)
