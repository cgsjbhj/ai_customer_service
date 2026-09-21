#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_webhook_api.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: send_message webhook 模式端到端集成测试
from typing import List
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from utils.logger_setup import logger

_ROBOT_KEY = "3b9784a2c69c4381aa4529612b35bb4f"


class TestWebhookSendMessage:
    """Webhook 模式 send_message 端点集成测试。"""

    @pytest.mark.asyncio
    async def test_webhook_no_robotkey_requires_jwt(self, db_client: AsyncClient) -> None:
        """不传 robotKey 且无 JWT token 应返回 401。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={"session_id": "test-session", "content": "hello"},
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_webhook_undefined_robotkey_rejected(self, db_client: AsyncClient) -> None:
        """未定义的 robotKey 应被拒绝。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={
                "robotKey": "unknown-key",
                "conversationId": "conv-1",
                "content": "hello",
                "type": "chat.message",
            },
        )
        assert resp.status_code == 400
        data = resp.json()
        assert "未定义的接入源" in data.get("msg", "")

    @pytest.mark.asyncio
    async def test_webhook_empty_whitelist_allows(self, db_client: AsyncClient) -> None:
        """空白名单且 robotKey 已定义应进入 webhook 流程 (不返回 403)。"""
        resp = await db_client.post(
            "/conversations/messages/send",
            json={
                "robotKey": "unknown-key",
                "conversationId": "conv-1",
                "content": "hello",
                "type": "chat.message",
            },
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_webhook_jwt_mode_with_auth(self, auth_client: AsyncClient) -> None:
        """JWT 模式 (不传 robotKey) 传有效 token 应进入异步任务流程。"""
        resp = await auth_client.post(
            "/conversations/messages/send",
            json={"session_id": "test-session-jwt", "content": "hello jwt"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 0


class TestWebhookMentionStrip:
    """webhook 模式 @机器人名 剥离集成测试 (pipeline 全链路)。"""

    @pytest.mark.asyncio
    async def test_group_chat_strips_mention(self, db_client: AsyncClient) -> None:
        """群聊带 @ 应剥离 @机器人名 后发布任务。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-group-1",
                    "content": "@麦闪闪2 这个金额是怎么计算的",
                    "isGroupChat": True,
                    "senderId": "12345",
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            payload = mock_publish.call_args[0][0]
            assert payload["content"] == "这个金额是怎么计算的"
            assert payload["is_group_chat"] is True

    @pytest.mark.asyncio
    async def test_only_mention_short_circuits(self, db_client: AsyncClient) -> None:
        """仅 @机器人名 (剥后空) 应短路不发布任务。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-group-2",
                    "content": "@麦闪闪2",
                    "isGroupChat": True,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            mock_publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_single_chat_not_strip(self, db_client: AsyncClient) -> None:
        """单聊消息不剥离 @机器人名。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-single-1",
                    "content": "@麦闪闪2 你好",
                    "isGroupChat": False,
                    "senderId": "67890",
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            payload = mock_publish.call_args[0][0]
            assert payload["content"] == "@麦闪闪2 你好"

    @pytest.mark.asyncio
    async def test_payload_carries_sender_id_user_id(self, db_client: AsyncClient) -> None:
        """任务载荷携带 senderId 对应的 user_id (门禁上线后群聊消息需 @机器人名 才放行)。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-sender-1",
                    "content": "@麦闪闪2 你好",
                    "isGroupChat": True,
                    "senderId": "12345",
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            payload = mock_publish.call_args[0][0]
            assert payload["user_id"] == 12345
            assert payload["client"] == "yjy_wework"


class TestWebhookMentionGate:
    """webhook 群聊 @机器人名 门禁集成测试。"""

    @pytest.mark.asyncio
    async def test_group_chat_without_mention_rejected(self, db_client: AsyncClient) -> None:
        """群聊未@消息被拦截: 200 空消息对, 不发布任务, WARNING 含 robotKey/conversationId/content 片段。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"
        records: List[str] = []
        sink_id = logger.add(records.append, level="WARNING")
        try:
            with (
                patch(
                    "app.services.webhook_service.get_redis_client",
                    new=AsyncMock(return_value=mock_client),
                ),
                patch(
                    "app.services.webhook_pipeline.get_redis_client",
                    return_value=mock_client,
                ),
                patch(
                    "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                    new=AsyncMock(),
                ) as mock_publish,
            ):
                resp = await db_client.post(
                    "/conversations/messages/send",
                    json={
                        "robotKey": _ROBOT_KEY,
                        "conversationId": "conv-gate-1",
                        "content": "万亿团餐大洗牌！13.6 万家团餐企业厮杀，国资、央厨供应链平台纷纷抢单",
                        "isGroupChat": True,
                        "type": "chat.message",
                    },
                )
            assert resp.status_code == 200
            assert resp.json()["data"]["question"] == ""
            mock_publish.assert_not_called()
            gate_logs = [m for m in records if "webhook 群聊未@拒收" in m]
            assert len(gate_logs) == 1
            assert _ROBOT_KEY in gate_logs[0]
            assert "conv-gate-1" in gate_logs[0]
            assert "万亿团餐大洗牌" in gate_logs[0]
        finally:
            logger.remove(sink_id)

    @pytest.mark.asyncio
    async def test_group_chat_mention_without_space_passes(self, db_client: AsyncClient) -> None:
        """群聊 @机器人名 后紧跟正文 (无空格) 也放行并剥离。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-gate-2",
                    "content": "@麦闪闪2红冲是什么?",
                    "isGroupChat": True,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            payload = mock_publish.call_args[0][0]
            assert payload["content"] == "红冲是什么?"

    @pytest.mark.asyncio
    async def test_single_chat_without_mention_passes(self, db_client: AsyncClient) -> None:
        """单聊未@消息不受门禁影响, 正常发布。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-gate-3",
                    "content": "红冲是什么?",
                    "isGroupChat": False,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            payload = mock_publish.call_args[0][0]
            assert payload["content"] == "红冲是什么?"

    @pytest.mark.asyncio
    async def test_group_chat_mention_in_middle_rejected(self, db_client: AsyncClient) -> None:
        """@不在开头 (文本中间) 被拦截。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-gate-4",
                    "content": "你好 @麦闪闪2",
                    "isGroupChat": True,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            mock_publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_group_chat_mention_other_robot_rejected(self, db_client: AsyncClient) -> None:
        """@其他成员 (非本机器人) 被拦截。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-gate-5",
                    "content": "@其他同事 帮我看下这个",
                    "isGroupChat": True,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            mock_publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_group_chat_empty_content_rejected(self, db_client: AsyncClient) -> None:
        """群聊空文本 (contentType=1, content="") 被拦截。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with (
            patch(
                "app.services.webhook_service.get_redis_client",
                new=AsyncMock(return_value=mock_client),
            ),
            patch(
                "app.services.webhook_pipeline.get_redis_client",
                return_value=mock_client,
            ),
            patch(
                "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                new=AsyncMock(),
            ) as mock_publish,
        ):
            resp = await db_client.post(
                "/conversations/messages/send",
                json={
                    "robotKey": _ROBOT_KEY,
                    "conversationId": "conv-gate-6",
                    "content": "",
                    "isGroupChat": True,
                    "type": "chat.message",
                },
            )
            assert resp.status_code == 200
            mock_publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_fail_close_empty_robot_name(self, db_client: AsyncClient) -> None:
        """robot_name 缺失 (fail-close): 群聊拦截、单聊放行 (patch resolve 注入绕过启动校验)。"""
        mock_client = AsyncMock()
        mock_client.execute_lua_script.return_value = "session-fixed"

        with patch("app.api.endpoints.conversations.webhook_config") as mock_cfg:
            mock_cfg.resolve.return_value = {"agent_id": "customer_service", "send_source": 1}
            with (
                patch(
                    "app.services.webhook_service.get_redis_client",
                    new=AsyncMock(return_value=mock_client),
                ),
                patch(
                    "app.services.webhook_pipeline.get_redis_client",
                    return_value=mock_client,
                ),
                patch(
                    "app.services.webhook_pipeline.RedisStreamProducer.publish_json",
                    new=AsyncMock(),
                ) as mock_publish,
            ):
                group_resp = await db_client.post(
                    "/conversations/messages/send",
                    json={
                        "robotKey": _ROBOT_KEY,
                        "conversationId": "conv-gate-fc-g",
                        "content": "@麦闪闪2 你好",
                        "isGroupChat": True,
                        "type": "chat.message",
                    },
                )
                single_resp = await db_client.post(
                    "/conversations/messages/send",
                    json={
                        "robotKey": _ROBOT_KEY,
                        "conversationId": "conv-gate-fc-s",
                        "content": "@麦闪闪2 你好",
                        "isGroupChat": False,
                        "type": "chat.message",
                    },
                )

        assert group_resp.status_code == 200
        assert group_resp.json()["data"]["question"] == ""
        assert single_resp.status_code == 200
        assert mock_publish.call_count == 1
        assert mock_publish.call_args[0][0]["content"] == "@麦闪闪2 你好"
