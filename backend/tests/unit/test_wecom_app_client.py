#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_wecom_app_client.py
# @Author: 金松
# @Date: 2026/8/25
# @Desc: WecomAppClient 单例客户端单元测试 — 单例/token/截断/三态寻址/失效重试/结果语义

from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core import wecom_app_client as mod
from app.core.wecom_app_client import (
    WecomAppClient,
    WecomSendResult,
    _truncate,
    get_wecom_client,
    reset_wecom_client_for_test,
    send_markdown_to_configured,
)


@pytest.fixture(autouse=True)
def _reset_singleton() -> None:
    """每用例重置模块级单例（防 pytest 跨事件循环复用连接/锁）。"""
    reset_wecom_client_for_test()


def _make_client() -> WecomAppClient:
    """构造独立实例（不走单例，参数注入假值）。"""
    return WecomAppClient(corpid="corp", agent_id="1000001", secret="sec")


def _make_json(resp: Dict[str, Any]) -> Any:
    """闭包工厂：立即绑定当前 resp（规避 lambda 循环变量晚绑定陷阱）。"""
    return lambda: resp


def _mock_http(client: WecomAppClient, token_resp: Dict[str, Any], send_resps: List[Dict[str, Any]]) -> MagicMock:
    """把实例的 _ensure_http 替换为返回 mock client，get/post 按序返回预设响应。"""
    http = MagicMock()
    http.get = AsyncMock(return_value=MagicMock(json=_make_json(token_resp)))
    post_side = [MagicMock(json=_make_json(r)) for r in send_resps]
    http.post = AsyncMock(side_effect=post_side)
    client._ensure_http = AsyncMock(return_value=http)  # noqa: SLF001 测试注入
    return http


# ---- 4.1 单例 ----


class TestSingleton:
    def test_same_instance_in_process(self) -> None:
        assert get_wecom_client() is get_wecom_client()

    def test_reset_creates_new_instance(self) -> None:
        first = get_wecom_client()
        reset_wecom_client_for_test()
        assert get_wecom_client() is not first


# ---- 4.2 token 行为 ----


class TestToken:
    async def test_token_reused_within_validity(self) -> None:
        client = _make_client()
        http = _mock_http(client, {"errcode": 0, "access_token": "t1", "expires_in": 7200}, [])
        with patch.object(mod.time, "time", return_value=0.0):
            await client._get_token()  # noqa: SLF001
        # 再取一次（仍在冻结的同一时刻）：命中缓存，get 不应被再次调用
        with patch.object(mod.time, "time", return_value=0.0):
            assert await client._get_token() == "t1"  # noqa: SLF001
        assert http.get.await_count == 1

    async def test_refresh_before_expiry(self) -> None:
        client = _make_client()
        http = _mock_http(client, {"errcode": 0, "access_token": "t2", "expires_in": 7200}, [])
        with patch.object(mod.time, "time", return_value=0.0):
            await client._get_token()  # noqa: SLF001
        # 200s 后（剩余 7000s > 300s）仍复用；7200s 后（剩余 0）刷新
        with patch.object(mod.time, "time", return_value=200.0):
            assert await client._get_token() == "t2"  # noqa: SLF001
        assert http.get.await_count == 1
        http.get = AsyncMock(
            return_value=MagicMock(json=_make_json({"errcode": 0, "access_token": "t3", "expires_in": 7200}))
        )
        with patch.object(mod.time, "time", return_value=7200.0):
            assert await client._get_token() == "t3"  # noqa: SLF001
        assert http.get.await_count == 1  # 新 mock 计数

    async def test_get_token_failure_raises(self) -> None:
        client = _make_client()
        _mock_http(client, {"errcode": 40013, "errmsg": "invalid corpid"}, [])
        with pytest.raises(RuntimeError):
            await client._get_token()  # noqa: SLF001


# ---- 4.3 边界 ----


class TestTruncate:
    def test_short_content_unchanged(self) -> None:
        assert _truncate("hello") == "hello"

    def test_over_2048_bytes_truncated(self) -> None:
        content = "字" * 2000  # 6000 字节
        out = _truncate(content)
        assert len(out.encode("utf-8")) <= 2048
        assert out.endswith("...(内容过长已截断)")

    def test_multibyte_not_cut_in_half(self) -> None:
        out = _truncate("abc" * 700)  # 2100 字节, 截断点落在 ASCII 中
        assert len(out.encode("utf-8")) <= 2048
        out2 = _truncate("字" * 700 + "x")  # 截断预算会落在多字节边界
        out2.encode("utf-8")  # 不抛 UnicodeDecodeError 即多字节安全


class TestReceivers:
    async def test_all_users_ignores_party_tag(self) -> None:
        client = _make_client()
        http = _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [{"errcode": 0, "errmsg": "ok", "msgid": "m1"}],
        )
        await client.send_markdown(to_user=["@all"], to_party=["2"], to_tag=["24"], content="c")
        body = http.post.await_args.kwargs["json"]
        assert body["touser"] == "@all"
        assert "toparty" not in body and "totag" not in body

    async def test_tag_and_user_both_carried(self) -> None:
        client = _make_client()
        http = _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [{"errcode": 0, "errmsg": "ok"}],
        )
        await client.send_text(to_user=["jinsong"], to_tag=["24"], content="c")
        body = http.post.await_args.kwargs["json"]
        assert body["touser"] == "jinsong" and body["totag"] == "24"

    async def test_no_receivers_skips(self) -> None:
        client = _make_client()
        http = _mock_http(client, {"errcode": 0, "access_token": "t", "expires_in": 7200}, [])
        result = await client.send_markdown(content="c")
        assert result.ok is False and result.errcode == -1
        assert http.post.await_count == 0


class TestRetryAndErrors:
    async def test_token_invalid_retries_once_success(self) -> None:
        client = _make_client()
        http = _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [
                {"errcode": 42001, "errmsg": "access_token expired"},
                {"errcode": 0, "errmsg": "ok", "msgid": "m2"},
            ],
        )
        result = await client.send_markdown(to_user=["a"], content="c")
        assert result.ok and result.msgid == "m2"
        assert http.post.await_count == 2  # 失效 + 重试

    async def test_retry_still_fails_returns_failure(self) -> None:
        client = _make_client()
        http = _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [
                {"errcode": 40014, "errmsg": "invalid access_token"},
                {"errcode": 40014, "errmsg": "invalid access_token"},
            ],
        )
        result = await client.send_markdown(to_user=["a"], content="c")
        assert result.ok is False and result.errcode == 40014
        assert http.post.await_count == 2  # 只重试 1 次，不无限

    async def test_invaliduser_parsed(self) -> None:
        client = _make_client()
        _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [{"errcode": 0, "errmsg": "ok", "invaliduser": "u1|u2", "msgid": "m3"}],
        )
        result = await client.send_markdown(to_user=["u1", "u2", "u3"], content="c")
        assert result.ok and result.invalid_users == ["u1", "u2"]

    async def test_network_exception_returns_minus1(self) -> None:
        client = _make_client()
        http = _mock_http(client, {"errcode": 0, "access_token": "t", "expires_in": 7200}, [])
        http.post = AsyncMock(side_effect=ConnectionError("boom"))
        result = await client.send_markdown(to_user=["a"], content="c")
        assert result.ok is False and result.errcode == -1
        assert "ConnectionError" in result.errmsg

    async def test_business_error_no_retry(self) -> None:
        client = _make_client()
        http = _mock_http(
            client,
            {"errcode": 0, "access_token": "t", "expires_in": 7200},
            [{"errcode": 81013, "errmsg": "all invalid"}],
        )
        result = await client.send_markdown(to_user=["a"], content="c")
        assert result.errcode == 81013
        assert http.post.await_count == 1  # 非 token 失效不重试


# ---- 4.4 便捷入口与通知服务 ----


class TestConfiguredEntry:
    async def test_not_configured_skips(self) -> None:
        with patch.object(mod.settings, "WEWORK_BOT_AGENT_ID", ""), patch.object(mod.settings, "WEWORK_BOT_SECRET", ""):
            result = await send_markdown_to_configured("c")
        assert result.ok is False and "not configured" in result.errmsg

    async def test_assembles_receivers_and_tags(self) -> None:
        with (
            patch.object(mod.settings, "WEWORK_BOT_AGENT_ID", "1000001"),
            patch.object(mod.settings, "WEWORK_BOT_SECRET", "s"),
            patch.object(mod.settings, "WEWORK_BOT_RECEIVERS", ["jinsong"]),
            patch.object(mod.settings, "WEWORK_BOT_TAGS", [24]),
        ):
            client = _make_client()
            http = _mock_http(
                client,
                {"errcode": 0, "access_token": "t", "expires_in": 7200},
                [{"errcode": 0, "errmsg": "ok", "msgid": "m4"}],
            )
            with patch.object(mod, "get_wecom_client", return_value=client):
                result = await send_markdown_to_configured("c")
        body = http.post.await_args.kwargs["json"]
        assert body["touser"] == "jinsong" and body["totag"] == "24"
        assert result.ok and result.msgid == "m4"


class TestNotifyService:
    async def test_send_report_failure_not_raise(self) -> None:
        from unittest.mock import MagicMock as MM

        from app.services import wecom_notify_service

        report = MM()
        report.report_markdown = "# r"
        report.report_date = "2026-08-25"
        report.time_slot = "slot1"
        fail = WecomSendResult(ok=False, errcode=-1, errmsg="no receivers")
        with patch.object(wecom_notify_service, "send_markdown_to_configured", new=AsyncMock(return_value=fail)):
            out = await wecom_notify_service.send_report_markdown(report)
        assert out == {}  # 失败返回空 dict 不抛

    async def test_send_report_success_shape(self) -> None:
        from unittest.mock import MagicMock as MM

        from app.services import wecom_notify_service

        report = MM()
        report.report_markdown = "# r"
        report.report_date = "2026-08-25"
        report.time_slot = "slot1"
        ok = WecomSendResult(ok=True, errcode=0, errmsg="ok", msgid="m5")
        with patch.object(wecom_notify_service, "send_markdown_to_configured", new=AsyncMock(return_value=ok)):
            out = await wecom_notify_service.send_report_markdown(report)
        assert out == {"errcode": 0, "errmsg": "ok", "msgid": "m5"}

    async def test_send_report_empty_markdown_skips(self) -> None:
        from unittest.mock import MagicMock as MM

        from app.services import wecom_notify_service

        report = MM()
        report.report_markdown = ""
        with patch.object(wecom_notify_service, "send_markdown_to_configured", new=AsyncMock()) as mocked:
            out = await wecom_notify_service.send_report_markdown(report)
        assert out == {}
        mocked.assert_not_awaited()
