#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_system_configs_api.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置接口集成测试 — 默认回落 / 保存往返 / 值域校验拒绝 / 日报超时独立配置端点
#        （spec: system-config「动态配置存取」「超时配置项」；
#        spec: chat-reply-timeout-metric「日报超时独立配置」）

from typing import Any, Dict

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def _get_reply_timeout(client: AsyncClient) -> Dict[str, Any]:
    resp = await client.post("/system-configs/reply-timeout/get")
    assert resp.status_code == 200
    return resp.json()["data"]


class TestSystemConfigsApi:
    """system-configs 端点。"""

    async def test_get_defaults_when_unconfigured(self, auth_client: AsyncClient) -> None:
        """未配置: 开关关 + 阈值 900 默认回落。"""
        data = await _get_reply_timeout(auth_client)

        assert data["enabled"] is False
        assert data["threshold_seconds"] == 900

    async def test_save_then_get_roundtrip(self, auth_client: AsyncClient) -> None:
        """保存开关与阈值后读回生效值。"""
        resp = await auth_client.post(
            "/system-configs/reply-timeout/save",
            json={"enabled": True, "threshold_seconds": 600},
        )
        assert resp.status_code == 200
        assert resp.json()["data"] == {"enabled": True, "threshold_seconds": 600}

        data = await _get_reply_timeout(auth_client)
        assert data["enabled"] is True and data["threshold_seconds"] == 600

    async def test_invalid_threshold_rejected(self, auth_client: AsyncClient) -> None:
        """阈值越界（0/3601）: 业务错误返回, 原值不变。"""
        await auth_client.post("/system-configs/reply-timeout/save", json={"enabled": False, "threshold_seconds": 900})

        for bad in (0, 3601):
            resp = await auth_client.post(
                "/system-configs/reply-timeout/save",
                json={"enabled": False, "threshold_seconds": bad},
            )
            assert resp.status_code == 400, f"阈值 {bad} 应返回 400"

        data = await _get_reply_timeout(auth_client)
        assert data["threshold_seconds"] == 900

    async def test_generic_get_unconfigured_key_returns_null(self, auth_client: AsyncClient) -> None:
        """通用读取未配置键: value=null 不报错。"""
        resp = await auth_client.post("/system-configs/get", json={"key": "not.exist.key"})
        assert resp.status_code == 200
        assert resp.json()["data"] == {"key": "not.exist.key", "value": None}


class TestReportPushApi:
    """报告推送配置端点（console-push-config）。"""

    async def test_get_falls_back_to_env(self, auth_client: AsyncClient) -> None:
        """未配置: 回落环境变量接收人（默认 wansilei）。"""
        resp = await auth_client.post("/system-configs/report-push/get")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert isinstance(data["enabled"], bool)
        assert isinstance(data["receivers"], list)

    async def test_save_invalid_receiver_rejected(self, auth_client: AsyncClient) -> None:
        """接收人不存在: 业务错误 400, 原配置不变。"""
        resp = await auth_client.post(
            "/system-configs/report-push/save",
            json={"enabled": True, "receivers": ["__ghost_user__"]},
        )
        assert resp.status_code == 400
        assert "__ghost_user__" in resp.json()["msg"]

    async def test_save_then_get_roundtrip(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """合法接收人（在职种子员工）: 保存后读回一致。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="it_push_receiver", name="推送接收人", is_active=True))
        await db_session.flush()

        resp = await auth_client.post(
            "/system-configs/report-push/save",
            json={"enabled": True, "receivers": ["it_push_receiver"]},
        )
        assert resp.status_code == 200
        assert resp.json()["data"] == {"enabled": True, "receivers": ["it_push_receiver"]}
        resp2 = await auth_client.post("/system-configs/report-push/get")
        got = resp2.json()["data"]
        assert got["receivers"] == ["it_push_receiver"]


class TestTimeoutRulesApi:
    """超时规则集接口（reply-timeout-rules）。"""

    async def test_get_defaults_empty(self, auth_client: AsyncClient) -> None:
        """未配置：空规则集 + 空白名单（=全员默认档）。"""
        resp = await auth_client.post("/system-configs/timeout-rules/get")
        assert resp.status_code == 200
        assert resp.json()["data"] == {"rules": [], "whitelist": []}

    async def test_save_and_roundtrip(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """保存规则与白名单后读回一致。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="it_rule_staff", name="规则员工", is_active=True))
        await db_session.flush()
        payload = {
            "rules": [{"name": "5分钟档", "staff_wx_ids": ["it_rule_staff"], "threshold_seconds": 300}],
            "whitelist": [{"word": "收到", "mode": "exact"}],
        }
        resp = await auth_client.post("/system-configs/timeout-rules/save", json=payload)
        assert resp.status_code == 200
        got = await auth_client.post("/system-configs/timeout-rules/get")
        assert got.json()["data"]["rules"][0]["threshold_seconds"] == 300

    async def test_invalid_threshold_rejected(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """阈值越界：400。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="it_rule_staff2", name="规则员工2", is_active=True))
        await db_session.flush()
        resp = await auth_client.post(
            "/system-configs/timeout-rules/save",
            json={
                "rules": [{"name": "坏档", "staff_wx_ids": ["it_rule_staff2"], "threshold_seconds": 10}],
                "whitelist": [],
            },
        )
        assert resp.status_code == 400

    async def test_ghost_staff_rejected(self, auth_client: AsyncClient) -> None:
        """规则含幽灵账号：400 点名。"""
        resp = await auth_client.post(
            "/system-configs/timeout-rules/save",
            json={"rules": [{"name": "幽灵", "staff_wx_ids": ["__nope__"], "threshold_seconds": 300}], "whitelist": []},
        )
        assert resp.status_code == 400
        assert "__nope__" in resp.json()["msg"]


class TestReportTimeoutApi:
    """日报超时独立配置端点（spec: chat-reply-timeout-metric「日报超时独立配置」）。"""

    async def test_get_defaults_when_unconfigured(self, auth_client: AsyncClient) -> None:
        """未配置: 阈值 900 默认回落 + 空规则。"""
        resp = await auth_client.post("/system-configs/report-timeout/get")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["threshold_seconds"] == 900
        assert data["rules"] == []

    async def test_save_threshold_then_get_roundtrip(self, auth_client: AsyncClient) -> None:
        """保存阈值后读回生效值；越界 400 原值不变。"""
        resp = await auth_client.post("/system-configs/report-timeout/save", json={"threshold_seconds": 1800})
        assert resp.status_code == 200
        assert resp.json()["data"]["threshold_seconds"] == 1800

        got = (await auth_client.post("/system-configs/report-timeout/get")).json()["data"]
        assert got["threshold_seconds"] == 1800

        for bad in (0, 3601):
            resp = await auth_client.post("/system-configs/report-timeout/save", json={"threshold_seconds": bad})
            assert resp.status_code == 400, f"阈值 {bad} 应返回 400"
        got = (await auth_client.post("/system-configs/report-timeout/get")).json()["data"]
        assert got["threshold_seconds"] == 1800

    async def test_save_rules_roundtrip_and_duty_rejected(
        self, auth_client: AsyncClient, db_session: AsyncSession
    ) -> None:
        """合法规则保存归一读回；值班类型 400 且原配置不变。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="it_rt_staff", name="日报规则员工", is_active=True))
        await db_session.flush()
        payload = {
            "rules": [
                {
                    "name": "日报30分钟档",
                    "staff_wx_ids": ["it_rt_staff"],
                    "threshold_seconds": 1800,
                    "room_keywords": ["央厨"],
                }
            ]
        }
        resp = await auth_client.post("/system-configs/report-timeout/rules/save", json=payload)
        assert resp.status_code == 200
        saved = resp.json()["data"]["rules"]
        assert saved[0]["threshold_seconds"] == 1800
        assert saved[0]["room_keywords"] == ["央厨"]

        got = (await auth_client.post("/system-configs/report-timeout/get")).json()["data"]
        assert got["rules"][0]["name"] == "日报30分钟档"

        duty = {"rules": [{"type": "duty", "name": "夜班", "threshold_seconds": 300, "notify_wx_ids": ["it_rt_staff"]}]}
        resp = await auth_client.post("/system-configs/report-timeout/rules/save", json=duty)
        assert resp.status_code == 400
        got = (await auth_client.post("/system-configs/report-timeout/get")).json()["data"]
        assert len(got["rules"]) == 1  # 原配置不变

    async def test_reminder_save_does_not_pollute_report_config(self, auth_client: AsyncClient) -> None:
        """与提醒配置互不影响：写提醒阈值不改变日报超时读数。"""
        await auth_client.post("/system-configs/reply-timeout/save", json={"enabled": True, "threshold_seconds": 300})
        got = (await auth_client.post("/system-configs/report-timeout/get")).json()["data"]
        assert got["threshold_seconds"] == 900


class TestFilterWordApi:
    """过滤词池端点（spec: timeout-filter-pool）：入池 → 词库 → 幂等 → 删除 → 预置保护。"""

    async def test_add_list_remove_flow(self, auth_client: AsyncClient) -> None:
        word = f"是{__name__.split('.')[-1][-4:]}"  # 用例内唯一词, 避免并发残留
        resp = await auth_client.post("/reply-timeout/filter-word/add", json={"word": word})
        assert resp.json()["code"] == 0 and resp.json()["data"]["added"] is True

        resp = await auth_client.post("/reply-timeout/filter-word/add", json={"word": word})
        assert resp.json()["data"]["added"] is False  # 幂等

        listed = (await auth_client.post("/reply-timeout/filter-word/list")).json()["data"]
        assert any(e.get("word") == word for e in listed["custom"])

        resp = await auth_client.post("/reply-timeout/filter-word/remove", json={"word": word})
        assert resp.json()["data"]["removed"] is True

    async def test_placeholder_rejected_and_preset_protected(self, auth_client: AsyncClient) -> None:
        resp = await auth_client.post("/reply-timeout/filter-word/add", json={"word": "【图片】"})
        assert resp.json()["code"] != 0

        resp = await auth_client.post("/reply-timeout/filter-word/remove", json={"word": "好的"})
        assert resp.json()["code"] != 0

    async def test_add_remove_commit_persisted(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """入池/删词端点必须显式 commit（回归 2026-11-17 生产丢失）。

        get_db 无自动提交; upsert 仅 flush——漏 commit 时请求 200 但请求结束回滚、
        词条永不落库。同 session 的 list 用例（read-your-own-writes）掩盖过该缺陷,
        此处以 commit spy 直接锁定端点行为。
        """
        from unittest.mock import patch

        word = f"落库{__name__.split('.')[-1][-4:]}"
        with patch.object(db_session, "commit", wraps=db_session.commit) as add_spy:
            resp = await auth_client.post("/reply-timeout/filter-word/add", json={"word": word})
            assert resp.json()["code"] == 0
            add_spy.assert_called()

        with patch.object(db_session, "commit", wraps=db_session.commit) as remove_spy:
            resp = await auth_client.post("/reply-timeout/filter-word/remove", json={"word": word})
            assert resp.json()["code"] == 0
            remove_spy.assert_called()
