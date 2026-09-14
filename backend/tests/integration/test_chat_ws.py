#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_ws.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: 对话 WebSocket 端点集成测试 (mock _authenticate/call_agent/持久化, 覆盖鉴权/消息/懒持久化/心跳/错误)

import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

import app.api.endpoints.chat_ws as chat_ws_mod
from app.main import app
from app.schemas.ws import pack_msg, unpack_msg
from app.services.token_service import TokenService
from app.utils.security import create_access_token, create_refresh_token
from tests.conftest import _FakeRedisClient

# 捕获真实 _authenticate 函数对象: 既有同步测试会直接改模块级 chat_ws_mod._authenticate 为 mock,
# 本类测试必须绕过该污染, 直接调用原始函数 (其内部全局名仍会命中 patch 后的模块属性)
_REAL_AUTHENTICATE = chat_ws_mod._authenticate


class _FakeDbCM:
    """async context manager 替代 chat_ws.AsyncSessionLocal (WS 鉴权单测不碰真实 DB)"""

    async def __aenter__(self) -> MagicMock:
        return MagicMock()

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


def _patch_ws_auth(fake_redis: _FakeRedisClient) -> MagicMock:
    """
    注入 chat_ws._authenticate 依赖: get_redis_client / AsyncSessionLocal / UserRepository
    :param fake_redis: 内存版 RedisClient
    :type fake_redis: _FakeRedisClient
    :return: patch 上下文管理器 (退出时恢复模块原状态)
    :rtype: MagicMock
    """
    user = MagicMock()
    user.id = 1
    user.is_active = True
    repo = MagicMock()
    repo.get_by_id = AsyncMock(return_value=user)
    return patch.multiple(
        "app.api.endpoints.chat_ws",
        get_redis_client=AsyncMock(return_value=fake_redis),
        AsyncSessionLocal=MagicMock(return_value=_FakeDbCM()),
        UserRepository=MagicMock(return_value=repo),
    )


def _mock_user() -> MagicMock:
    """构造 mock 已启用用户 (id=1)"""
    user = MagicMock()
    user.id = 1
    user.is_active = True
    return user


def _auth(ws) -> dict:
    """发送 auth 帧并返回 auth_ok 响应"""
    ws.send_bytes(pack_msg({"type": "auth", "token": "any", "v": 1}))
    return unpack_msg(ws.receive_bytes())


def test_auth_success() -> None:
    """鉴权成功: 返回 auth_ok (code=0) + 欢迎语"""
    with TestClient(app) as client:
        # mock 鉴权返回用户
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = AsyncMock(return_value="mock回复")
        with client.websocket_connect("/ws/chat") as ws:
            resp = _auth(ws)
            assert resp["type"] == "auth"
            assert resp["code"] == 0
            assert resp["data"]["welcome"]


def test_auth_fail_closes() -> None:
    """鉴权失败: 返回 auth_fail (code!=0) 后关闭连接"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=None)
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_bytes(pack_msg({"type": "auth", "token": "bad", "v": 1}))
            resp = unpack_msg(ws.receive_bytes())
            assert resp["type"] == "auth"
            assert resp["code"] != 0


def test_first_message_no_session_id() -> None:
    """第1条消息: reply 不含 session_id (懒持久化未触发)"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = AsyncMock(return_value="mock回复")
        chat_ws_mod.ConversationRepository = MagicMock()
        chat_ws_mod._persist_producer.publish_json = AsyncMock()
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(pack_msg({"type": "message", "content": "你好", "msg_id": "m1", "v": 1}))
            resp = unpack_msg(ws.receive_bytes())
            assert resp["type"] == "reply"
            assert resp["code"] == 0
            assert resp["data"]["msg_id"] == "m1"
            assert resp["data"]["answer"] == "mock回复"
            assert "session_id" not in resp["data"]


def test_second_message_creates_session_shell() -> None:
    """第2条消息: 生成 session_id (reply 带 sid) + 调用 create_with_messages 建壳"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = AsyncMock(return_value="mock回复")
        mock_repo_cls = MagicMock()
        mock_repo_cls.return_value.create_with_messages = AsyncMock()
        chat_ws_mod.ConversationRepository = mock_repo_cls
        chat_ws_mod._persist_producer.publish_json = AsyncMock()
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(pack_msg({"type": "message", "content": "q1", "msg_id": "m1", "v": 1}))
            unpack_msg(ws.receive_bytes())
            ws.send_bytes(pack_msg({"type": "message", "content": "q2", "msg_id": "m2", "v": 1}))
            resp = unpack_msg(ws.receive_bytes())
            assert resp["type"] == "reply"
            assert resp["code"] == 0
            assert "session_id" in resp["data"]
            mock_repo_cls.return_value.create_with_messages.assert_called_once()
            # 建壳 user_id 必须传 str(users.id) (user_id 列已改 String(64), 评审 C1)
            _, create_kwargs = mock_repo_cls.return_value.create_with_messages.call_args
            assert create_kwargs["user_id"] == "1"


def test_third_message_publishes_persist() -> None:
    """第3条消息: 发 persist 任务异步追加 (调用 _persist_producer.publish_json)"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = AsyncMock(return_value="mock回复")
        mock_repo_cls = MagicMock()
        mock_repo_cls.return_value.create_with_messages = AsyncMock()
        chat_ws_mod.ConversationRepository = mock_repo_cls
        mock_publish = AsyncMock()
        chat_ws_mod._persist_producer.publish_json = mock_publish
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            for i in range(1, 4):
                ws.send_bytes(
                    pack_msg(
                        {
                            "type": "message",
                            "content": f"q{i}",
                            "msg_id": f"m{i}",
                            "v": 1,
                        }
                    )
                )
                unpack_msg(ws.receive_bytes())
            # 第1条内存, 第2条建壳, 第3条发 persist
            mock_publish.assert_called_once()


def test_ping_pong() -> None:
    """心跳: ping → pong"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(pack_msg({"type": "ping", "v": 1}))
            resp = unpack_msg(ws.receive_bytes())
            assert resp["type"] == "pong"


def test_unauth_ignores_message_then_auth() -> None:
    """未鉴权态: message 帧被忽略 (不调 agent), auth 仍可正常处理"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        mock_call = AsyncMock(return_value="mock回复")
        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = mock_call
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_bytes(pack_msg({"type": "message", "content": "x", "msg_id": "m1", "v": 1}))
            resp = _auth(ws)
            assert resp["type"] == "auth"
            assert resp["code"] == 0
            mock_call.assert_not_called()


def test_call_agent_error_returns_internal_error() -> None:
    """call_agent 异常: 返回 reply code=INTERNAL_ERROR, 连接保持"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        chat_ws_mod.call_agent = AsyncMock(side_effect=Exception("LLM 挂了"))
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(pack_msg({"type": "message", "content": "x", "msg_id": "m1", "v": 1}))
            resp = unpack_msg(ws.receive_bytes())
            assert resp["type"] == "reply"
            assert resp["code"] != 0
            assert resp["data"]["msg_id"] == "m1"


class TestWsHandshakeAuth:
    """M1: WS 握手校验 type=access + Redis 会话 (spec: WebSocket 握手校验会话)"""

    async def test_refresh_token_rejected(self) -> None:
        """验证 refresh_token 走 WS 握手被拒 (type != access -> None)"""
        fake_redis = _FakeRedisClient()
        # 即便建了会话, type 校验先于会话校验拦截
        ts = TokenService(fake_redis)
        await ts.store_session(1, "dev-1", "j1", int(time.time()))
        refresh = create_refresh_token(
            subject="1",
            device_id="dev-1",
            session_created_at=datetime.now(timezone.utc),
        )
        with _patch_ws_auth(fake_redis):
            result = await _REAL_AUTHENTICATE(refresh)
        assert result is None

    async def test_revoked_session_rejected(self) -> None:
        """验证登出吊销后旧 access 握手被拒 (会话不存在 -> None)"""
        fake_redis = _FakeRedisClient()
        ts = TokenService(fake_redis)
        await ts.store_session(1, "dev-1", "j1", int(time.time()))
        await ts.revoke_device(1, "dev-1")
        access = create_access_token(subject="1", device_id="dev-1")
        with _patch_ws_auth(fake_redis):
            result = await _REAL_AUTHENTICATE(access)
        assert result is None

    async def test_valid_access_with_session_passes(self) -> None:
        """验证有效 access + 会话存在 -> 握手通过返回用户"""
        fake_redis = _FakeRedisClient()
        ts = TokenService(fake_redis)
        await ts.store_session(1, "dev-1", "j1", int(time.time()))
        access = create_access_token(subject="1", device_id="dev-1")
        with _patch_ws_auth(fake_redis):
            result = await _REAL_AUTHENTICATE(access)
        assert result is not None
        assert result.id == 1

    async def test_valid_access_without_session_rejected(self) -> None:
        """验证有 access 但从未建会话 (会话不存在) -> 握手被拒"""
        fake_redis = _FakeRedisClient()
        access = create_access_token(subject="1", device_id="dev-nosession")
        with _patch_ws_auth(fake_redis):
            result = await _REAL_AUTHENTICATE(access)
        assert result is None


class _FakeResumeDb:
    """async CM 返回可控 mock db (覆盖 _resolve_resume/_handle_auth 的直连查询)"""

    def __init__(self, db: MagicMock) -> None:
        self._db = db

    async def __aenter__(self) -> MagicMock:
        return self._db

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


def _make_resume_query_result(conv):
    """构造 scalar_one_or_none 返回可控的查询结果"""
    result = MagicMock()
    result.scalar_one_or_none.return_value = conv
    return result


def test_resume_auth_loads_history_and_persists_async() -> None:
    """续聊链路 (评审 C1): str 列下归属校验通过 → 历史加载 → 后续消息走异步追加"""
    conv = MagicMock()
    conv.messages_json = [{"question_seq_id": 1, "question": "q1", "answer": "a1"}]
    conv.agent_id = "customer_service"
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_make_resume_query_result(conv))
    mock_repo_cls = MagicMock()
    mock_publish = AsyncMock()
    # patch.object 退出自动恢复模块属性, 不向同进程后续测试泄漏 mock (审查 W3)
    with (
        TestClient(app) as client,
        patch.object(chat_ws_mod, "_authenticate", new=AsyncMock(return_value=_mock_user())),
        patch.object(chat_ws_mod, "call_agent", new=AsyncMock(return_value="mock回复")),
        patch.object(chat_ws_mod, "AsyncSessionLocal", new=MagicMock(return_value=_FakeResumeDb(mock_db))),
        patch.object(chat_ws_mod, "ConversationRepository", new=mock_repo_cls),
        patch.object(chat_ws_mod._persist_producer, "publish_json", new=mock_publish),
        client.websocket_connect("/ws/chat") as ws,
    ):
        ws.send_bytes(pack_msg({"type": "auth", "token": "t", "session_id": "resume-sid-1", "v": 1}))
        resp = unpack_msg(ws.receive_bytes())
        assert resp["type"] == "auth"
        assert resp["code"] == 0
        assert resp["data"]["session_id"] == "resume-sid-1"
        # 续聊场景消息走 persist 异步追加, 不再建壳
        ws.send_bytes(pack_msg({"type": "message", "content": "q2", "msg_id": "m1", "v": 1}))
        reply = unpack_msg(ws.receive_bytes())
        assert reply["type"] == "reply"
        assert reply["code"] == 0
        mock_publish.assert_awaited_once()
        mock_repo_cls.assert_not_called()


def test_resume_auth_rejects_foreign_session() -> None:
    """续聊归属校验失败 (非本用户会话): 返回未授权 (覆盖 _resolve_resume False 路径)"""
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_make_resume_query_result(None))
    with (
        TestClient(app) as client,
        patch.object(chat_ws_mod, "_authenticate", new=AsyncMock(return_value=_mock_user())),
        patch.object(chat_ws_mod, "AsyncSessionLocal", new=MagicMock(return_value=_FakeResumeDb(mock_db))),
        client.websocket_connect("/ws/chat") as ws,
    ):
        ws.send_bytes(pack_msg({"type": "auth", "token": "t", "session_id": "foreign-sid", "v": 1}))
        resp = unpack_msg(ws.receive_bytes())
        assert resp["type"] == "auth"
        assert resp["code"] != 0
