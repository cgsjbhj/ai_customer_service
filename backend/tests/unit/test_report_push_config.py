#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_report_push_config.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 报告推送配置单测 — 环境变量回落 / 写读往返 / 接收人校验 / 推送出口三分支
#        （spec: system-config「报告推送配置项」，change: console-push-config）

from types import SimpleNamespace
from typing import List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.staff import Staff
from app.services.report_push_service import push_report_markdown
from app.services.system_config_service import SystemConfigService

_CFG_MOD = "app.services.system_config_service"
_PUSH_MOD = "app.services.report_push_service"

ENV = SimpleNamespace(REPORT_SHARE_AUTO_PUSH=True, WEWORK_BOT_RECEIVERS=["env_a", "env_b"], WEWORK_BOT_TAGS=[])


def _env_settings():
    return ENV


async def _seed_staff(db: AsyncSession, wx_ids: List[str]) -> None:
    for wx in wx_ids:
        db.add(Staff(wx_user_id=wx, name=f"员工{wx}", is_active=True))
    await db.flush()


class TestReportPushConfig:
    """get/save_report_push_config：回落 / 往返 / 校验。"""

    async def test_unconfigured_falls_back_to_env(self, db_session: AsyncSession, monkeypatch) -> None:
        """未配置：开关与接收人均回落环境变量值。"""
        monkeypatch.setattr(f"{_CFG_MOD}.settings", ENV)
        config = await SystemConfigService(db_session).get_report_push_config()

        assert config.enabled is True
        assert config.receivers == ["env_a", "env_b"]

    async def test_save_then_read_roundtrip(self, db_session: AsyncSession, monkeypatch) -> None:
        """保存后读回：去重排序、变更人落库。"""
        monkeypatch.setattr(f"{_CFG_MOD}.settings", ENV)
        await _seed_staff(db_session, ["s_b", "s_a"])

        config = await SystemConfigService(db_session).save_report_push(
            enabled=False, receivers=["s_a", "s_b", "s_a"], updated_by="admin"
        )

        assert config.enabled is False
        assert config.receivers == ["s_a", "s_b"]
        reread = await SystemConfigService(db_session).get_report_push_config()
        assert reread.receivers == ["s_a", "s_b"] and reread.enabled is False

    async def test_invalid_receiver_rejected(self, db_session: AsyncSession, monkeypatch) -> None:
        """接收人不存在/已离职：整体拒绝并点名。"""
        monkeypatch.setattr(f"{_CFG_MOD}.settings", ENV)
        await _seed_staff(db_session, ["s_ok"])

        with pytest.raises(AppException) as exc:
            await SystemConfigService(db_session).save_report_push(enabled=True, receivers=["s_ok", "ghost"])

        assert "ghost" in str(exc.value)

    async def test_empty_receivers_rejected(self, db_session: AsyncSession, monkeypatch) -> None:
        """接收人列表为空：拒绝。"""
        monkeypatch.setattr(f"{_CFG_MOD}.settings", ENV)
        with pytest.raises(AppException):
            await SystemConfigService(db_session).save_report_push(enabled=True, receivers=["  "])

    async def test_corrupt_values_fall_back_to_env(self, db_session: AsyncSession, monkeypatch) -> None:
        """库内值类型漂移：回落环境变量不报错。"""
        monkeypatch.setattr(f"{_CFG_MOD}.settings", ENV)
        from app.repositories.system_config import SystemConfigRepository

        repo = SystemConfigRepository(db_session)
        await repo.upsert("report_push.enabled", "not-bool")
        await repo.upsert("report_push.receivers", "not-a-list")

        config = await SystemConfigService(db_session).get_report_push_config()

        assert config.enabled is True
        assert config.receivers == ["env_a", "env_b"]


class TestPushReportMarkdown:
    """推送出口三分支：跳过 / 按人 / 标签回落 / 无接收人。"""

    @staticmethod
    def _db_with_config(enabled: bool, receivers: List[str]) -> MagicMock:
        svc = MagicMock()
        svc.get_report_push_config = AsyncMock(return_value=SimpleNamespace(enabled=enabled, receivers=receivers))
        db = MagicMock()
        with patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)):
            pass
        return db, svc

    async def test_disabled_skips(self) -> None:
        """开关关闭：不触任何发送通道。"""
        db, svc = self._db_with_config(False, ["a"])
        with (
            patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)),
            patch(f"{_PUSH_MOD}.get_wecom_client") as client_factory,
            patch(f"{_PUSH_MOD}.send_markdown_to_configured", new=AsyncMock()) as tag_send,
        ):
            ok = await push_report_markdown(db, "content")

        assert ok is False
        client_factory.assert_not_called()
        tag_send.assert_not_awaited()

    async def test_ignore_enabled_sends_even_when_disabled(self) -> None:
        """手动推送（ignore_enabled=True）：开关关闭仍按统一接收人解析发送。"""
        db, svc = self._db_with_config(False, ["a", "b"])
        send = AsyncMock(return_value=SimpleNamespace(ok=True, errmsg="ok"))
        client = MagicMock()
        client.send_markdown = send
        with (
            patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)),
            patch(f"{_PUSH_MOD}.get_wecom_client", return_value=client),
        ):
            ok = await push_report_markdown(db, "content", ignore_enabled=True)

        assert ok is True
        assert send.await_args.kwargs["to_user"] == ["a", "b"]

    async def test_receivers_direct_push(self) -> None:
        """接收人已配置：按人寻址直发。"""
        db, svc = self._db_with_config(True, ["a", "b"])
        send = AsyncMock(return_value=SimpleNamespace(ok=True, errmsg="ok"))
        client = MagicMock()
        client.send_markdown = send
        with (
            patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)),
            patch(f"{_PUSH_MOD}.get_wecom_client", return_value=client),
        ):
            ok = await push_report_markdown(db, "**日报**")

        assert ok is True
        send.assert_awaited_once()
        kwargs = send.await_args.kwargs
        assert kwargs["to_user"] == ["a", "b"] and kwargs["content"] == "**日报**"

    async def test_empty_receivers_with_tags_falls_back(self) -> None:
        """接收人空且环境变量有标签：沿用标签通道（兼容上线）。"""
        db, svc = self._db_with_config(True, [])
        tag_send = AsyncMock(return_value=SimpleNamespace(ok=True, errmsg="ok"))
        with (
            patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)),
            patch(f"{_PUSH_MOD}.settings", SimpleNamespace(WEWORK_BOT_TAGS=[24])),
            patch(f"{_PUSH_MOD}.send_markdown_to_configured", tag_send),
        ):
            ok = await push_report_markdown(db, "content")

        assert ok is True
        tag_send.assert_awaited_once_with("content")

    async def test_no_receivers_no_tags_skips(self) -> None:
        """接收人空且无标签：跳过并记警告。"""
        db, svc = self._db_with_config(True, [])
        with (
            patch(f"{_PUSH_MOD}.SystemConfigService", MagicMock(return_value=svc)),
            patch(f"{_PUSH_MOD}.settings", SimpleNamespace(WEWORK_BOT_TAGS=[])),
            patch(f"{_PUSH_MOD}.send_markdown_to_configured", new=AsyncMock()) as tag_send,
        ):
            ok = await push_report_markdown(db, "content")

        assert ok is False
        tag_send.assert_not_awaited()
