#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_token_service.py
# @Author: 金松
# @Date: 2026/8/5
# @Desc: TokenService (Redis 会话服务) 单元测试 — 轮换/宽限/吊销/绝对超时/WATCH 原子性

import json
import time
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, Mock

from redis.exceptions import WatchError

from app.core.config import settings
from app.services.token_service import (
    REFRESH_SESSION_PREFIX,
    USER_DEVICES_PREFIX,
    TokenService,
)

_TS = int(time.time())


def _base_value(active_jti: str = "j1", grace=None, session_created_at: int = _TS) -> str:
    """构造会话 value 的 JSON 字符串"""
    return json.dumps(
        {
            "active_jti": active_jti,
            "grace": grace if grace is not None else [],
            "session_created_at": session_created_at,
        }
    )


def _make_conn(raw_value=None, execute_side_effect=None):
    """构造 _conn 的 AsyncMock (含 pipeline mock)"""
    conn = AsyncMock()
    pipe = AsyncMock()
    pipe.watch = AsyncMock()
    pipe.get = AsyncMock(return_value=raw_value)
    pipe.multi = Mock()
    pipe.set = Mock()
    pipe.execute = AsyncMock(side_effect=execute_side_effect)
    pipe.reset = AsyncMock()
    conn.pipeline = Mock(return_value=pipe)
    conn.set = AsyncMock()
    conn.exists = AsyncMock(return_value=1)
    conn.delete = AsyncMock()
    conn.sadd = AsyncMock()
    conn.smembers = AsyncMock(return_value={"dev-1", "dev-2"})
    return conn, pipe


def _make_service(conn):
    """构造 mock redis + TokenService"""
    redis = MagicMock()
    redis.get_conn = AsyncMock(return_value=conn)
    return TokenService(redis)


class TestStoreSession:
    """store_session — 登录写会话 + SADD 设备索引"""

    async def test_store_writes_session_and_index(self) -> None:
        """验证写会话 key (value 含 active_jti) 并 SADD 设备索引"""
        conn, _ = _make_conn()
        service = _make_service(conn)
        session_ts = int(time.time())

        await service.store_session(42, "dev-42", "jti-1", session_ts)

        key = TokenService._session_key(42, "dev-42")
        conn.set.assert_called_once()
        call_key, call_value, call_kwargs = (
            conn.set.call_args[0][0],
            conn.set.call_args[0][1],
            conn.set.call_args[1],
        )
        assert call_key == key
        assert REFRESH_SESSION_PREFIX in key
        value = json.loads(call_value)
        assert value["active_jti"] == "jti-1"
        assert value["grace"] == []
        assert value["session_created_at"] == session_ts
        # TTL = 绝对剩余 (session_created_at + 7d - now), 正数
        assert call_kwargs["ex"] > 0
        conn.sadd.assert_called_once_with(TokenService._device_index_key(42), "dev-42")


class TestSessionExists:
    """session_exists — get_current_user 会话校验"""

    async def test_exists_true(self) -> None:
        """验证 key 存在返回 True"""
        conn, _ = _make_conn()
        service = _make_service(conn)
        conn.exists = AsyncMock(return_value=1)
        assert await service.session_exists(1, "dev-1") is True

    async def test_exists_false(self) -> None:
        """验证 key 不存在返回 False"""
        conn, _ = _make_conn()
        service = _make_service(conn)
        conn.exists = AsyncMock(return_value=0)
        assert await service.session_exists(1, "dev-1") is False


class TestVerifyAndRotate:
    """verify_and_rotate — 轮换 + 60s 宽限 (D4)"""

    async def test_active_hit_rotates(self) -> None:
        """验证 active_jti 命中 -> 轮换: 新 jti 成为 active, 旧 jti 进宽限槽, 绝对 TTL 不延长"""
        conn, pipe = _make_conn(raw_value=_base_value(active_jti="j1"))
        service = _make_service(conn)
        now = int(time.time())

        result = await service.verify_and_rotate(42, "dev-42", "j1")

        assert result.action == "rotate"
        assert result.new_jti is not None and result.new_jti != "j1"
        assert result.session_created_at == _TS
        # 写回: active 换新, grace 槽位存旧, until = now + 宽限
        pipe.set.assert_called_once()
        write_value = json.loads(pipe.set.call_args[0][1])
        assert write_value["active_jti"] == result.new_jti
        assert len(write_value["grace"]) == 1
        assert write_value["grace"][0]["jti"] == "j1"
        assert write_value["grace"][0]["until"] >= now + settings.REFRESH_GRACE_SECONDS - 1
        assert write_value["grace"][0]["until"] <= now + settings.REFRESH_GRACE_SECONDS + 1
        assert write_value["session_created_at"] == _TS
        # 绝对 TTL 不变 (仍按 session_created_at + 7d 起算)
        ex = pipe.set.call_args[1]["ex"]
        expected_ttl = _TS + settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400 - now
        assert abs(ex - expected_ttl) <= 1
        pipe.execute.assert_awaited_once()

    async def test_grace_hit_reuses_active_no_new_jti(self) -> None:
        """验证 grace 槽位命中且未超宽限 -> 复用 active, 不增发 jti, 不写回"""
        grace_until = int(time.time()) + 30
        grace = [{"jti": "old-jti", "until": grace_until}]
        conn, pipe = _make_conn(raw_value=_base_value(active_jti="j-current", grace=grace))
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "old-jti")

        assert result.action == "reuse"
        assert result.active_jti == "j-current"
        assert result.new_jti is None
        assert result.session_created_at == _TS
        pipe.set.assert_not_called()
        pipe.execute.assert_not_awaited()

    async def test_key_missing_invalid(self) -> None:
        """验证会话 key 不存在 (含绝对超时 key 已过期) -> invalid"""
        conn, _ = _make_conn(raw_value=None)
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "j1")

        assert result.action == "invalid"

    async def test_old_jti_replay_past_grace_rejected(self) -> None:
        """验证旧 jti 重放且已超宽限 -> invalid"""
        grace = [{"jti": "stale-jti", "until": _TS - 10}]
        conn, _ = _make_conn(raw_value=_base_value(active_jti="j-current", grace=grace))
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "stale-jti")

        assert result.action == "invalid"

    async def test_unknown_jti_invalid(self) -> None:
        """验证既非 active 也非 grace 的 jti -> invalid"""
        conn, _ = _make_conn(raw_value=_base_value(active_jti="j1"))
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "totally-unknown")

        assert result.action == "invalid"

    async def test_watch_conflict_retries_and_rotates(self) -> None:
        """验证 WATCH 冲突 (WatchError) 自动重试, 不双重轮换 (R1 原子性)"""
        conn, pipe = _make_conn(
            raw_value=_base_value(active_jti="j1"),
            execute_side_effect=[WatchError, None],
        )
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "j1")

        assert result.action == "rotate"
        assert pipe.watch.await_count == 2  # 第一次冲突后重试
        assert pipe.execute.await_count == 2

    async def test_consecutive_rotations_keep_first_jti_in_grace(self) -> None:
        """验证 60s 内连续 3 次轮换后, 持有第 1 个旧 jti 的标签页仍在宽限内能 reuse (m1 多槽位不互踢)"""
        state: Dict[str, str] = {"value": _base_value(active_jti="j1")}
        conn, pipe = _make_conn(raw_value=None)
        pipe.get = AsyncMock(side_effect=lambda key: state["value"])

        def _set(key: str, val: str, ex: int = None, **kwargs: Any) -> None:
            state["value"] = val

        pipe.set = Mock(side_effect=_set)
        service = _make_service(conn)

        # 连续 3 次轮换: 用上一轮签发的新 jti 作为下一轮请求 (j1 -> j2 -> j3 -> j4)
        current = "j1"
        rotated: List[str] = [current]
        for _ in range(3):
            result = await service.verify_and_rotate(42, "dev-42", current)
            assert result.action == "rotate"
            current = result.new_jti  # type: ignore[assignment]
            rotated.append(current)
        assert current != "j1"

        value = json.loads(state["value"])
        assert value["active_jti"] == current
        # 三轮旧 jti 全部保留在宽限槽 (多槽位不互踢)
        assert [slot["jti"] for slot in value["grace"]] == rotated[:-1]

        # 持有第 1 个旧 jti (j1) 的标签页仍在宽限内 -> 复用当前 active, 不增发
        reuse = await service.verify_and_rotate(42, "dev-42", "j1")
        assert reuse.action == "reuse"
        assert reuse.active_jti == current
        assert reuse.new_jti is None
        assert pipe.set.call_count == 3  # 仅轮换写回 3 次, reuse 不写回

    async def test_watch_conflict_exhausts_retries_invalid(self) -> None:
        """验证 WatchError 连续冲突 5 次达重试上限 -> invalid (m7 防活锁)"""
        conn, pipe = _make_conn(
            raw_value=_base_value(active_jti="j1"),
            execute_side_effect=[WatchError] * 5,
        )
        service = _make_service(conn)

        result = await service.verify_and_rotate(42, "dev-42", "j1")

        assert result.action == "invalid"
        assert pipe.watch.await_count == 5  # 正好重试 5 次, 不无限循环


class TestRevoke:
    """revoke_device / revoke_user — 吊销 (D8)"""

    async def test_revoke_device_deletes_session_key(self) -> None:
        """验证按设备吊销删除 auth:refresh:{H}"""
        conn, _ = _make_conn()
        service = _make_service(conn)

        await service.revoke_device(42, "dev-42")

        conn.delete.assert_called_once_with(TokenService._session_key(42, "dev-42"))

    async def test_revoke_user_deletes_all_device_keys_and_index(self) -> None:
        """验证按用户吊销遍历 device 索引删所有会话 key + 索引"""
        conn, _ = _make_conn()
        conn.smembers = AsyncMock(return_value={"dev-1", "dev-2"})
        service = _make_service(conn)

        await service.revoke_user(42)

        key1 = TokenService._session_key(42, "dev-1")
        key2 = TokenService._session_key(42, "dev-2")
        conn.delete.assert_called_once()
        called_keys = conn.delete.call_args[0]
        assert set(called_keys) == {key1, key2, f"{USER_DEVICES_PREFIX}42"}

    async def test_revoke_user_no_devices_only_deletes_index(self) -> None:
        """验证设备索引为空时仅删索引 key"""
        conn, _ = _make_conn()
        conn.smembers = AsyncMock(return_value=set())
        service = _make_service(conn)

        await service.revoke_user(42)

        conn.delete.assert_called_once_with(f"{USER_DEVICES_PREFIX}42")


class TestAbsoluteTtl:
    """_absolute_ttl — 绝对超时计算"""

    def test_ttl_equals_session_plus_7d_minus_now(self) -> None:
        """验证 TTL = session_created_at + 7d - now (轮换不延长)"""
        service = _make_service(_make_conn()[0])
        session_ts = int(time.time()) - 100
        now = int(time.time())
        expected = session_ts + settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400 - now
        ttl = service._absolute_ttl(session_ts)
        assert abs(ttl - expected) <= 1

    def test_ttl_floor_at_1(self) -> None:
        """验证已过绝对超时的会话 TTL 下限为 1 秒"""
        service = _make_service(_make_conn()[0])
        expired_ts = int(time.time()) - settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400 - 100
        assert service._absolute_ttl(expired_ts) == 1
