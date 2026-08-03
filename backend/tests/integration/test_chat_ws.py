#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_ws.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: 对话 WebSocket 端点集成测试 (mock _authenticate/call_agent/持久化, 覆盖鉴权/消息/懒持久化/心跳/错误)

from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.ws import pack_msg, unpack_msg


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
