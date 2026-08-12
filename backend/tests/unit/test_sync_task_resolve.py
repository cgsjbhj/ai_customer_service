#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_sync_task_resolve.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: sync_task._resolve_image_metas 单测 — 验证 DB 预检跨批去重种子 + 仅 image 消息编排

from datetime import date
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.chat_image_service import ChatImageMeta
from scheduler.chat_sync.sync_task import _resolve_image_metas


def _img(msgid: str, md5: str) -> Dict[str, Any]:
    """构造一条 image 消息"""
    return {"msgid": msgid, "msgtype": "image", "md5sum": md5, "sdkfileid": "sid"}


def _txt(msgid: str) -> Dict[str, Any]:
    """构造一条 text 消息"""
    return {"msgid": msgid, "msgtype": "text", "content": "hi"}


class TestResolveImageMetas:
    """_resolve_image_metas (DB 预检 + 批内去重编排) 覆盖"""

    async def test_precheck_seeds_existing_and_loops_only_images(self) -> None:
        """预检 md5 集合正确, 仅 image 消息经 resolve_image_meta, existing_by_md5 由预检播种"""
        messages_by_date = {date(2026, 8, 2): [_img("m1", "A"), _txt("t1"), _img("m2", "B")]}

        record_a = MagicMock()
        record_a.file_md5 = "A"

        repo_mock = MagicMock()
        repo_mock.find_existing_by_md5s = AsyncMock(return_value=[record_a])

        captured: List[Dict[str, Any]] = []

        async def fake_resolve(_sdk: Any, msg: Dict[str, Any], existing_by_md5: Any, _uploaded: Any) -> ChatImageMeta:
            # 快照当前 existing_by_md5 键集, 避免后续 uploaded_by_md5 增长影响断言
            captured.append({"msgid": msg["msgid"], "existing_keys": set(existing_by_md5.keys())})
            return ChatImageMeta(
                md5sum=msg["md5sum"],
                filesize_kb=1,
                file_name=f"{msg['msgid']}.jpg",
                access_url=f"https://b.cos.r.myqcloud.com/{msg['msgid']}",
                file_key=msg["msgid"],
            )

        with (
            patch(
                "scheduler.chat_sync.sync_task.FileRecordRepository",
                return_value=repo_mock,
            ),
            patch("scheduler.chat_sync.sync_task.resolve_image_meta", new=fake_resolve),
        ):
            image_metas = await _resolve_image_metas(MagicMock(), MagicMock(), messages_by_date)

        # 预检以 md5 集合 {A, B} 调用 (文本消息无 md5 不在内)
        repo_mock.find_existing_by_md5s.assert_awaited_once()
        called_md5s = set(repo_mock.find_existing_by_md5s.await_args.args[0])
        assert called_md5s == {"A", "B"}
        # 仅两条 image 消息被编排 (文本消息 t1 跳过)
        assert {c["msgid"] for c in captured} == {"m1", "m2"}
        # 首条编排时 existing_by_md5 已含预检命中的 A
        first = next(c for c in captured if c["msgid"] == "m1")
        assert "A" in first["existing_keys"]
        # 返回按 msgid 索引
        assert set(image_metas.keys()) == {"m1", "m2"}

    async def test_no_image_messages_returns_empty(self) -> None:
        """无 image 消息 → 预检空集, 不调 resolve_image_meta, 返回空 dict"""
        messages_by_date = {date(2026, 8, 2): [_txt("t1"), _txt("t2")]}

        repo_mock = MagicMock()
        repo_mock.find_existing_by_md5s = AsyncMock(return_value=[])

        with (
            patch(
                "scheduler.chat_sync.sync_task.FileRecordRepository",
                return_value=repo_mock,
            ),
            patch("scheduler.chat_sync.sync_task.resolve_image_meta", new=AsyncMock()) as mock_resolve,
        ):
            image_metas = await _resolve_image_metas(MagicMock(), MagicMock(), messages_by_date)

        repo_mock.find_existing_by_md5s.assert_awaited_once_with([])
        mock_resolve.assert_not_awaited()
        assert image_metas == {}
