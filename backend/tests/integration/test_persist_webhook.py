#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_persist_webhook.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: persist 持久化与 webhook 回调测试 — _invoke_callback (mock httpx) + append_message (行锁追加)

from unittest.mock import MagicMock

import utils.consumer as consumer_mod
from utils.consumer import _invoke_callback


class _MockAsyncClient:
    """mock httpx.AsyncClient: async context manager + post 返回可控"""

    def __init__(self, post_return=None, post_exc=None, **kwargs) -> None:
        self._return = post_return
        self._exc = post_exc

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, json=None):
        if self._exc is not None:
            raise self._exc
        return self._return


async def test_invoke_callback_success(monkeypatch) -> None:
    """webhook 回调成功 (2xx): 不抛异常"""
    monkeypatch.setattr(
        consumer_mod.httpx,
        "AsyncClient",
        lambda **kw: _MockAsyncClient(post_return=MagicMock(status_code=200)),
    )
    await _invoke_callback("http://x/cb", "sid", {"answer": "hi"})


async def test_invoke_callback_non_2xx_silent(monkeypatch) -> None:
    """webhook 回调非 2xx: 仅记日志, 不抛异常"""
    monkeypatch.setattr(
        consumer_mod.httpx,
        "AsyncClient",
        lambda **kw: _MockAsyncClient(post_return=MagicMock(status_code=500)),
    )
    await _invoke_callback("http://x/cb", "sid", {"answer": "hi"})


async def test_invoke_callback_failure_silent(monkeypatch) -> None:
    """webhook 回调连接失败: 不抛异常 (不阻塞 Stream 消费)"""
    monkeypatch.setattr(
        consumer_mod.httpx,
        "AsyncClient",
        lambda **kw: _MockAsyncClient(post_exc=Exception("连接失败")),
    )
    await _invoke_callback("http://x/cb", "sid", {"answer": "hi"})


async def test_append_message_appends(db_session) -> None:
    """append_message 行锁追加: 多次追加正确累积"""
    from uuid import uuid4

    from app.models.conversation import Conversation
    from app.models.user import User
    from app.repositories.conversation import ConversationRepository

    user = User(
        username=f"append-user-{uuid4().hex[:6]}",
        nickname="t",
        password_hash="x",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    session_id = f"append-sid-{uuid4().hex[:8]}"
    conv = Conversation(
        session_id=session_id,
        user_id=user.id,
        agent_id="a",
        title="t",
        messages_json=[],
    )
    db_session.add(conv)
    await db_session.flush()

    repo = ConversationRepository(db_session)
    r1 = await repo.append_message(session_id, user.id, {"question": "q1", "answer": "a1"})
    assert r1 is not None
    assert len(r1.messages_json) == 1
    r2 = await repo.append_message(session_id, user.id, {"question": "q2", "answer": "a2"})
    assert len(r2.messages_json) == 2


async def test_append_message_not_found(db_session) -> None:
    """append_message 会话不存在: 返回 None"""
    from app.repositories.conversation import ConversationRepository

    repo = ConversationRepository(db_session)
    result = await repo.append_message("nonexistent-sid", 999999, {"question": "q", "answer": "a"})
    assert result is None
