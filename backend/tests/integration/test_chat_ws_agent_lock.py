#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_ws_agent_lock.py
# @Author: 金松
# @Date: 2026/7/20
# @Desc: 对话 WebSocket Agent 会话级锁定集成测试 (续聊锁定/新建锁定/默认 agent)

from contextlib import asynccontextmanager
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


def _mock_resume_conv(agent_id: str) -> MagicMock:
    """构造续聊会话对象 (含 agent_id 与历史消息)"""
    conv = MagicMock()
    conv.agent_id = agent_id
    conv.messages_json = []
    return conv


def _patch_session_factory(chat_ws_mod, resume_conv: MagicMock = None) -> MagicMock:
    """patch AsyncSessionLocal 为 fake session, 避免触碰真实 DB; 续聊查询返回 resume_conv"""
    mock_repo_cls = MagicMock()
    mock_repo_cls.return_value.create_with_messages = AsyncMock()

    @asynccontextmanager
    async def _fake_session():
        db = MagicMock()
        db.commit = AsyncMock()
        if resume_conv is not None:
            result = MagicMock()
            result.scalar_one_or_none.return_value = resume_conv
            db.execute = AsyncMock(return_value=result)
        chat_ws_mod.ConversationRepository = mock_repo_cls
        yield db

    chat_ws_mod.AsyncSessionLocal = _fake_session
    return mock_repo_cls


def _auth(ws, session_id: str = None) -> dict:
    """发送 auth 帧并返回响应 (可选 session_id 续聊)"""
    payload = {"type": "auth", "token": "any", "v": 1}
    if session_id:
        payload["session_id"] = session_id
    ws.send_bytes(pack_msg(payload))
    return unpack_msg(ws.receive_bytes())


def test_resume_locks_original_agent() -> None:
    """续聊锁定: 会话原 agent=X, message 帧带 agent_id=Y, 实际仍用 X"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        mock_call = AsyncMock(return_value="mock回复")
        chat_ws_mod.call_agent = mock_call
        chat_ws_mod._persist_producer.publish_json = AsyncMock()
        chat_ws_mod._resolve_resume = AsyncMock(return_value=True)
        _patch_session_factory(chat_ws_mod, resume_conv=_mock_resume_conv(agent_id="agent_x"))
        with client.websocket_connect("/ws/chat") as ws:
            resp = _auth(ws, session_id="sess_resume")
            assert resp["code"] == 0
            ws.send_bytes(
                pack_msg(
                    {
                        "type": "message",
                        "content": "续聊问",
                        "msg_id": "m1",
                        "agent_id": "agent_y",
                        "v": 1,
                    }
                )
            )
            unpack_msg(ws.receive_bytes())
            # call_agent 第1参数为 agent_id, 应为续聊锁定的 agent_x 而非帧内 agent_y
            assert mock_call.await_args.args[0] == "agent_x"


def test_new_session_locks_first_message_agent() -> None:
    """新建锁定: 首条 message 带 agent_id=Z, 第二条带不同 agent_id, 两条全程用 Z"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        mock_call = AsyncMock(return_value="mock回复")
        chat_ws_mod.call_agent = mock_call
        chat_ws_mod._persist_producer.publish_json = AsyncMock()
        mock_repo_cls = _patch_session_factory(chat_ws_mod)
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(
                pack_msg(
                    {
                        "type": "message",
                        "content": "q1",
                        "msg_id": "m1",
                        "agent_id": "agent_z",
                        "v": 1,
                    }
                )
            )
            unpack_msg(ws.receive_bytes())
            ws.send_bytes(
                pack_msg(
                    {
                        "type": "message",
                        "content": "q2",
                        "msg_id": "m2",
                        "agent_id": "agent_other",
                        "v": 1,
                    }
                )
            )
            unpack_msg(ws.receive_bytes())
            used_agents = [call.args[0] for call in mock_call.await_args_list]
            assert used_agents == ["agent_z", "agent_z"]
            # 第2条建会话壳, 落库 agent_id 应为锁定的 agent_z 而非帧内 agent_other
            assert mock_repo_cls.return_value.create_with_messages.await_args.kwargs["agent_id"] == "agent_z"


def test_new_session_defaults_to_customer_service() -> None:
    """默认 agent: 新建首条 message 不带 agent_id, 用默认 customer_service"""
    with TestClient(app) as client:
        import app.api.endpoints.chat_ws as chat_ws_mod

        chat_ws_mod._authenticate = AsyncMock(return_value=_mock_user())
        mock_call = AsyncMock(return_value="mock回复")
        chat_ws_mod.call_agent = mock_call
        chat_ws_mod._persist_producer.publish_json = AsyncMock()
        _patch_session_factory(chat_ws_mod)
        with client.websocket_connect("/ws/chat") as ws:
            _auth(ws)
            ws.send_bytes(pack_msg({"type": "message", "content": "你好", "msg_id": "m1", "v": 1}))
            unpack_msg(ws.receive_bytes())
            assert mock_call.await_args.args[0] == "customer_service"
