#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_wecom_webhook_client.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 群机器人 webhook 发送器单测 — 成功/非200/errcode≠0/异常三态（全 mock httpx, spec: timeout-admin-group-push）

from unittest.mock import AsyncMock, MagicMock, patch

from app.core import wecom_webhook_client as mod
from app.core.wecom_webhook_client import send_group_markdown


def _resp(status: int = 200, errcode: int = 0) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.json = MagicMock(return_value={"errcode": errcode, "errmsg": "ok"})
    return resp


class TestSendGroupMarkdown:
    """三态：成功 True / 失败 False 不抛。"""

    async def test_success(self) -> None:
        client = MagicMock()
        client.post = AsyncMock(return_value=_resp())
        with patch(f"{mod.__name__}._get_client", AsyncMock(return_value=client)):
            assert await send_group_markdown("https://example/hook", "hi") is True
        client.post.assert_awaited_once()

    async def test_non_200_returns_false(self) -> None:
        client = MagicMock()
        client.post = AsyncMock(return_value=_resp(status=500))
        with patch(f"{mod.__name__}._get_client", AsyncMock(return_value=client)):
            assert await send_group_markdown("https://example/hook", "hi") is False

    async def test_errcode_nonzero_returns_false(self) -> None:
        client = MagicMock()
        client.post = AsyncMock(return_value=_resp(errcode=93000))
        with patch(f"{mod.__name__}._get_client", AsyncMock(return_value=client)):
            assert await send_group_markdown("https://example/hook", "hi") is False

    async def test_exception_returns_false_not_raise(self) -> None:
        with patch(f"{mod.__name__}._get_client", AsyncMock(side_effect=RuntimeError("net down"))):
            assert await send_group_markdown("https://example/hook", "hi") is False

    async def test_digest_filtering_in_push_admin_digest(self) -> None:
        """digest 辅助：开关关/无条目跳过, 有条目发送。"""
        from app.services.reply_timeout_remind import build_admin_digest, push_admin_digest

        content = build_admin_digest(
            [
                {
                    "room_name": "群A",
                    "roomid": "r1",
                    "waited_seconds": 960,
                    "excerpt": "何时发货",
                    "rule_name": "5分钟档",
                    "notify_for": ["luyu"],
                }
            ]
        )
        assert "群A" in content and "luyu" in content and "16 分钟" in content

        assert await push_admin_digest({"enabled": False, "webhook_url": "https://x"}, []) is False
        assert await push_admin_digest({"enabled": True, "webhook_url": "https://x"}, []) is False
        with patch("app.services.reply_timeout_remind.send_group_markdown", AsyncMock(return_value=True)) as send:
            ok = await push_admin_digest(
                {"enabled": True, "webhook_url": "https://x"},
                [
                    {
                        "room_name": "群A",
                        "roomid": "r1",
                        "waited_seconds": 60,
                        "excerpt": "e",
                        "rule_name": "r",
                        "notify_for": ["a"],
                    }
                ],
            )
        assert ok is True and send.await_count == 1
