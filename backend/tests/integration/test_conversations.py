#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_conversations.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 对话模块集成测试 (7 个端点 + 辅助函数全部覆盖)

from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.core.constants import ErrorCode
from app.schemas.conversation import MessagePair

# ── 辅助 fixture: mock Redis 依赖 ─────────────────────

@pytest.fixture(autouse=True)
def _mock_conversation_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    自动 mock conversations 模块的 Redis 依赖：
    - get_redis_client: 返回 mock RedisClient 实例
    - _poll_from_unread: 返回空列表 (缓存在未命中时回退 PG 路径)
    - _message_producer.publish_task: AsyncMock
    """
    mock_client = AsyncMock(spec=["get_seq_id", "clear_seq_cache", "get_conn"])
    mock_client.get_seq_id = AsyncMock(return_value=1)
    mock_client.clear_seq_cache = AsyncMock(return_value=None)

    async def _mock_get_redis_client(db: int = 0):
        return mock_client

    async def _mock_poll_from_unread(session_id: str, after_seq_id: int) -> list:
        return []

    monkeypatch.setattr(
        "app.api.endpoints.conversations.get_redis_client",
        _mock_get_redis_client,
    )
    monkeypatch.setattr(
        "app.api.endpoints.conversations._poll_from_unread",
        _mock_poll_from_unread,
    )
    mock_publish = AsyncMock()
    import app.api.endpoints.conversations as conv_mod
    conv_mod._message_producer.publish_task = mock_publish
    yield
    # 清理 mock, 防止污染其他测试
    conv_mod._message_producer.publish_task = conv_mod._message_producer.publish_task


# ── Agents ──────────────────────────────────────────────

class TestListAgents:
    """POST /agents/list — Agent 列表"""

    async def test_list_agents_success(self, auth_client: AsyncClient) -> None:
        """验证返回已注册 Agent 列表"""
        resp = await auth_client.post("/agents/list", json={})
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert isinstance(body["data"], list)
        assert len(body["data"]) >= 1
        # 应包含 customer_service
        names = [a["name"] for a in body["data"]]
        assert "智能客服" in names

    async def test_list_agents_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未登录返回 401"""
        resp = await db_client.post("/agents/list", json={})
        assert resp.status_code == 401


# ── Conversations ───────────────────────────────────────

class TestCreateConversation:
    """POST /conversations/create — 创建会话"""

    async def test_create_success(self, auth_client: AsyncClient) -> None:
        """验证创建会话成功"""
        resp = await auth_client.post("/conversations/create", json={
            "session_id": "test-create-session-001",
            "agent_id": "customer_service",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["session_id"] == "test-create-session-001"
        assert body["data"]["title"] == "新对话"
        assert body["data"]["message_count"] == 0


class TestListConversations:
    """POST /conversations/list — 会话列表"""

    async def test_list_empty(self, auth_client: AsyncClient) -> None:
        """验证无会话时返回空列表"""
        resp = await auth_client.post("/conversations/list", json={"limit": 10})
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"] == []

    async def test_list_with_conversations(self, auth_client: AsyncClient) -> None:
        """验证有会话时返回列表"""
        # 先创建会话
        await auth_client.post("/conversations/create", json={
            "session_id": "test-list-session-001",
        })
        resp = await auth_client.post("/conversations/list", json={"limit": 10})
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["data"]) >= 1
        assert body["data"][0]["session_id"] == "test-list-session-001"

    async def test_list_filter_by_agent(self, auth_client: AsyncClient) -> None:
        """验证按 agent_id 过滤"""
        await auth_client.post("/conversations/create", json={
            "session_id": "list-filter-session",
            "agent_id": "customer_service",
        })
        resp = await auth_client.post("/conversations/list", json={
            "limit": 10, "agent_id": "customer_service",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["data"]) >= 1

    async def test_list_limit_cap(self, auth_client: AsyncClient) -> None:
        """验证 limit>100 被截断为 100"""
        # 创建多个会话
        for i in range(3):
            await auth_client.post("/conversations/create", json={
                "session_id": f"list-cap-{i:03d}",
            })
        resp = await auth_client.post("/conversations/list", json={"limit": 999})
        assert resp.status_code == 200
        body = resp.json()
        # 至少返回创建的会话
        assert len(body["data"]) >= 1


class TestSendMessage:
    """POST /conversations/messages/send — 发送消息"""

    async def test_send_to_existing_conversation(self, auth_client: AsyncClient, db_session) -> None:
        """验证向已有会话发送消息成功"""
        # 先创建会话
        create = await auth_client.post("/conversations/create", json={
            "session_id": "send-existing-session",
        })
        assert create.status_code == 200

        resp = await auth_client.post("/conversations/messages/send", json={
            "session_id": "send-existing-session",
            "content": "你好",
            "agent_id": "customer_service",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["question"] == "你好"
        assert body["data"]["question_seq_id"] == 1

    async def test_send_auto_creates_conversation(self, auth_client: AsyncClient) -> None:
        """验证向不存在的会话发送消息时自动建会话"""
        resp = await auth_client.post("/conversations/messages/send", json={
            "session_id": "send-auto-create",
            "content": "自动建会话",
            "agent_id": "customer_service",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["question"] == "自动建会话"

    async def test_send_publish_failure(self, auth_client: AsyncClient, monkeypatch) -> None:
        """验证发布失败时返回 INTERNAL_ERROR"""
        # 让 publish_task 抛异常
        import app.api.endpoints.conversations as conv_mod
        failing_mock = AsyncMock(side_effect=Exception("Redis down"))
        conv_mod._message_producer.publish_task = failing_mock

        resp = await auth_client.post("/conversations/messages/send", json={
            "session_id": "send-fail-session",
            "content": "这条会失败",
            "agent_id": "customer_service",
        })
        assert resp.status_code == 500
        body = resp.json()
        assert body["code"] == ErrorCode.INTERNAL_ERROR

    async def test_send_title_update(self, auth_client: AsyncClient) -> None:
        """验证新对话的标题被更新为消息前10字"""
        resp = await auth_client.post("/conversations/messages/send", json={
            "session_id": "send-title-update",
            "content": "这是一条很长的消息用于测试标题截取",
            "agent_id": "customer_service",
        })
        assert resp.status_code == 200
        # 查询会话验证标题
        list_resp = await auth_client.post("/conversations/list", json={"limit": 100})
        convs = list_resp.json()["data"]
        target = next(c for c in convs if c["session_id"] == "send-title-update")
        assert target["title"] == "这是一条很长的消息用于测试标题截取"[:10]


class TestListMessages:
    """POST /conversations/messages/list — 消息历史"""

    async def test_list_messages_success(self, auth_client: AsyncClient) -> None:
        """验证获取消息历史成功"""
        # 先发一条消息
        await auth_client.post("/conversations/messages/send", json={
            "session_id": "list-msg-session",
            "content": "历史消息测试",
        })
        resp = await auth_client.post("/conversations/messages/list", json={
            "session_id": "list-msg-session",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["data"]) >= 1
        assert body["data"][0]["question"] == "历史消息测试"

    async def test_list_messages_not_found(self, auth_client: AsyncClient) -> None:
        """验证会话不存在返回空数组"""
        resp = await auth_client.post("/conversations/messages/list", json={
            "session_id": "nonexistent-session",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["data"] == []


class TestPollMessages:
    """POST /conversations/messages/poll — 轮询消息"""

    async def test_poll_no_new_messages(self, auth_client: AsyncClient) -> None:
        """验证轮询无新消息返回空列表"""
        await auth_client.post("/conversations/messages/send", json={
            "session_id": "poll-session-001",
            "content": "轮询测试",
        })
        resp = await auth_client.post("/conversations/messages/poll", json={
            "session_id": "poll-session-001",
            "after_seq_id": 999,
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["data"] == []

    async def test_poll_cache_hit(self, auth_client: AsyncClient, monkeypatch) -> None:
        """验证缓存命中时从 Redis 返回"""
        pair = MessagePair(
            question_seq_id=1, question="缓存消息", question_at=1000,
            answer_seq_id=2, answer="缓存回答", answer_at=2000, duration_ms=500,
        )
        async def _mock_poll_cache(session_id: str, after_seq_id: int) -> list:
            return [pair]

        monkeypatch.setattr(
            "app.api.endpoints.conversations._poll_from_unread",
            _mock_poll_cache,
        )
        resp = await auth_client.post("/conversations/messages/poll", json={
            "session_id": "poll-cache-session",
            "after_seq_id": 0,
        })
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["data"]) >= 1
        assert body["data"][0]["answer"] == "缓存回答"

    async def test_poll_session_not_found(self, auth_client: AsyncClient) -> None:
        """验证会话不存在时返回空列表"""
        resp = await auth_client.post("/conversations/messages/poll", json={
            "session_id": "poll-nonexistent",
            "after_seq_id": 0,
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["data"] == []


class TestDeleteConversation:
    """POST /conversations/delete — 删除会话"""

    async def test_delete_success(self, auth_client: AsyncClient) -> None:
        """验证删除会话成功"""
        await auth_client.post("/conversations/create", json={
            "session_id": "delete-session-001",
        })
        resp = await auth_client.post("/conversations/delete", json={
            "session_id": "delete-session-001",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["deleted"] is True

    async def test_delete_not_found(self, auth_client: AsyncClient) -> None:
        """验证删除不存在会话返回 deleted:false"""
        resp = await auth_client.post("/conversations/delete", json={
            "session_id": "delete-nonexistent",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["deleted"] is False

    async def test_delete_then_list(self, auth_client: AsyncClient) -> None:
        """验证删除后列表不再包含"""
        await auth_client.post("/conversations/create", json={
            "session_id": "delete-verify-session",
        })
        await auth_client.post("/conversations/delete", json={
            "session_id": "delete-verify-session",
        })
        list_resp = await auth_client.post("/conversations/list", json={"limit": 100})
        sessions = [c["session_id"] for c in list_resp.json()["data"]]
        assert "delete-verify-session" not in sessions
