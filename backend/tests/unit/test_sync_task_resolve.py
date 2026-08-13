#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_sync_task_resolve.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: sync_task 单测 — image_metas 预检编排/target_dates 含当天/persist_by_date status 判定

from datetime import date
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.collection_tracker import CollectionTracker
from app.services.chat_image_service import ChatImageMeta
from scheduler.chat_sync.persister import ChatPersister
from scheduler.chat_sync.sync_task import _build_target_dates_async, _resolve_image_metas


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


class TestBuildTargetDatesAsync:
    """_build_target_dates_async 覆盖 — 含启动当天、前一天、缺失日期，去重降序"""

    async def test_includes_today_yesterday_and_missing(self) -> None:
        """
        目标日期含启动当天、前一天、缺失日期，去重后降序排序。
        """
        today = date(2026, 8, 12)
        # 假设补拉窗口内有缺失日期 8-9
        tracker_repo = MagicMock()
        tracker_repo.get_missing_dates = AsyncMock(return_value=[date(2026, 8, 9)])

        targets = await _build_target_dates_async(today, tracker_repo)

        # 含当天、前一天、缺失
        assert date(2026, 8, 12) in targets  # today
        assert date(2026, 8, 11) in targets  # yesterday
        assert date(2026, 8, 9) in targets  # missing
        # 降序
        assert targets == sorted(targets, reverse=True)
        # 去重（无重复）
        assert len(targets) == len(set(targets))

    async def test_no_missing_dates_still_has_today_and_yesterday(self) -> None:
        """
        无缺失日期时，目标日期仍含当天和前一天。
        """
        today = date(2026, 8, 12)
        tracker_repo = MagicMock()
        tracker_repo.get_missing_dates = AsyncMock(return_value=[])

        targets = await _build_target_dates_async(today, tracker_repo)

        assert targets == [date(2026, 8, 12), date(2026, 8, 11)]


class TestPersistByDateStatus:
    """persist_by_date 采集状态判定覆盖 — 当天 partial、非当天 success"""

    async def test_today_marked_partial_non_today_marked_success(self) -> None:
        """
        当天 (collect_date == today) 标记 partial，非当天标记 success。
        """
        today = date(2026, 8, 12)
        messages_by_date = {
            date(2026, 8, 12): [{"msgid": "m1", "msgtype": "text", "roomid": "wr_a", "room_name": "群A"}],  # 当天
            date(2026, 8, 11): [{"msgid": "m2", "msgtype": "text", "roomid": "wr_b", "room_name": "群B"}],  # 前一天
        }

        # mock ChatRecordRepository.upsert(返回 (record, 净增量)) 与 CollectionTrackerRepository.mark_collected
        chat_repo_mock = MagicMock()
        chat_repo_mock.upsert = AsyncMock(return_value=(MagicMock(), 1))
        tracker_repo_mock = MagicMock()
        tracker_repo_mock.mark_collected = AsyncMock()

        session_mock = AsyncMock()
        session_mock.__aenter__ = AsyncMock(return_value=session_mock)
        session_mock.__aexit__ = AsyncMock(return_value=None)

        with (
            patch("scheduler.chat_sync.persister.ChatRecordRepository", return_value=chat_repo_mock),
            patch("scheduler.chat_sync.persister.CollectionTrackerRepository", return_value=tracker_repo_mock),
        ):
            persister = ChatPersister(session_factory=MagicMock(return_value=session_mock))
            await persister.persist_by_date(
                messages_by_date=messages_by_date,
                last_seq=1000,
                today=today,
            )

        # mark_collected 被调两次，按 collect_date 索引校验 status
        calls = {c.kwargs["collect_date"]: c for c in tracker_repo_mock.mark_collected.await_args_list}
        assert calls[date(2026, 8, 12)].kwargs["status"] == CollectionTracker.STATUS_PARTIAL
        assert calls[date(2026, 8, 11)].kwargs["status"] == CollectionTracker.STATUS_SUCCESS


class TestTimezoneCST:
    """today_cst / CST 时区解耦覆盖 — 不依赖系统本地时区"""

    def test_today_cst_equals_cst_date_not_system_date(self) -> None:
        """
        today_cst() 返回东八区日期，与 fetcher 的 CST 归日基准一致。
        在 UTC 16:00~24:00 时段（CST 已跨入次日），today_cst() 应比 date.today()(UTC) 晚一天；
        此处只断言 today_cst 与 now(CST).date() 恒等，证明它确实固定读 CST 而非系统时区。
        """
        from datetime import datetime

        from utils.time_utils import CST, today_cst

        assert today_cst() == datetime.now(CST).date()
