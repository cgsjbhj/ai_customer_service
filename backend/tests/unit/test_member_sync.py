#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_member_sync.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 每日全量成员同步（已知群来源 chat_record_days / 逐群 upsert / 失败群跳过 / 缓存回写）

from datetime import timedelta
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

from scheduler.chat_sync.member_sync import sync_known_room_members
from utils.time_utils import today_cst


def _make_mocks(rooms: List[Tuple[str, Any]]) -> Tuple[MagicMock, Dict[str, Any]]:
    """
    构造 member_sync 的依赖 mock 集（repo / 缓存 / session 工厂）。

    :param rooms: list_recent_roomids 返回值 (roomid, room_name_hint) 列表
    :type rooms: List[Tuple[str, Any]]
    :return: (session 工厂 mock, 供断言的实例字典)
    :rtype: Tuple[MagicMock, Dict[str, Any]]
    """
    chat_repo_instance = MagicMock()
    chat_repo_instance.list_recent_roomids = AsyncMock(return_value=rooms)
    wecom_repo_instance = MagicMock()
    wecom_repo_instance.bulk_upsert_from_group = AsyncMock()
    cache_instance = MagicMock()
    cache_instance.get = AsyncMock(return_value=None)
    cache_instance.set = AsyncMock()

    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock())
    session.commit = AsyncMock()
    session.__aenter__.return_value = session  # async with 进入后仍拿到本 session（断言可达）
    session_factory = MagicMock(return_value=session)
    return session_factory, {
        "session": session,
        "chat_repo": chat_repo_instance,
        "wecom_repo": wecom_repo_instance,
        "cache": cache_instance,
        "ChatRecordRepository": MagicMock(return_value=chat_repo_instance),
        "WecomExternalUserRepository": MagicMock(return_value=wecom_repo_instance),
        "RoomDetailCache": MagicMock(return_value=cache_instance),
    }


def _apply_patches(mocks: Dict[str, Any]):
    """
    对 member_sync 模块命名空间打全量补丁。

    :param mocks: _make_mocks 产出的实例字典
    :type mocks: Dict[str, Any]
    :return: patch 上下文管理器列表
    """
    import contextlib

    stack = contextlib.ExitStack()
    for name in ("ChatRecordRepository", "WecomExternalUserRepository", "RoomDetailCache"):
        stack.enter_context(patch(f"scheduler.chat_sync.member_sync.{name}", mocks[name]))
    stack.enter_context(patch("scheduler.chat_sync.member_sync.asyncio.sleep", new=AsyncMock()))
    return stack


class TestSyncKnownRoomMembers:
    """sync_known_room_members — 已知群全量刷新"""

    async def test_upserts_each_room_with_update_existing(self) -> None:
        """逐群 bulk_upsert(update_existing=True)，群名优先取详情 name、缺失回退行内 hint"""
        session_factory, mocks = _make_mocks(
            [
                ("wr_a", "旧行群名A"),
                ("wr_b", None),
            ]
        )
        api = MagicMock()
        api.get_group_detail = AsyncMock(
            side_effect=[
                {"name": "新群名A", "member_list": [{"userid": "u1", "type": 2}]},
                {"name": "", "member_list": [{"userid": "u2", "type": 1}]},
            ]
        )

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (2, 2)
        calls = mocks["wecom_repo"].bulk_upsert_from_group.call_args_list
        assert calls[0].kwargs == {
            "roomid": "wr_a",
            "group_name": "新群名A",
            "members": [{"userid": "u1", "type": 2}],
            "target_userid": "maiyun",
            "update_existing": True,
        }
        assert calls[1].kwargs["group_name"] == ""  # 详情无 name 且 hint 为 None → 空串

    async def test_known_rooms_from_chat_record_days_window(self) -> None:
        """已知群取 chat_record_days 近 30 天 distinct roomid（today-30 起算）"""
        session_factory, mocks = _make_mocks([("wr_a", "群A")])
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value={"name": "群A", "member_list": [{"userid": "u1"}]})

        with _apply_patches(mocks):
            await sync_known_room_members(session_factory, api, "maiyun")

        called_since = mocks["chat_repo"].list_recent_roomids.call_args.args[0]
        assert called_since == today_cst() - timedelta(days=30)

    async def test_false_detail_room_skipped(self) -> None:
        """群详情 False（非客户群/已解散/异常降级）跳过，不写 wecom_external_users"""
        session_factory, mocks = _make_mocks([("wr_bad", "坏群"), ("wr_ok", "好群")])
        api = MagicMock()
        api.get_group_detail = AsyncMock(
            side_effect=[
                False,  # wr_bad: 返回 False
                {"name": "好群", "member_list": [{"userid": "u1"}]},
            ]
        )

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (1, 2)
        assert mocks["wecom_repo"].bulk_upsert_from_group.await_count == 1
        assert mocks["wecom_repo"].bulk_upsert_from_group.call_args.kwargs["roomid"] == "wr_ok"

    async def test_api_exception_degrades_to_false_and_cached(self) -> None:
        """API 异常降级 False 并回写缓存（跨轮不重复调用失败接口）"""
        session_factory, mocks = _make_mocks([("wr_x", None)])
        api = MagicMock()
        api.get_group_detail = AsyncMock(side_effect=RuntimeError("boom"))

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (0, 1)
        mocks["cache"].set.assert_awaited_once_with("wr_x", False)

    async def test_empty_member_list_skipped(self) -> None:
        """member_list 为空的群跳过"""
        session_factory, mocks = _make_mocks([("wr_empty", "空群")])
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value={"name": "空群", "member_list": []})

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (0, 1)
        mocks["wecom_repo"].bulk_upsert_from_group.assert_not_awaited()

    async def test_no_known_rooms_short_circuits(self) -> None:
        """无已知群时返回 (0, 0)，不调 API"""
        session_factory, mocks = _make_mocks([])
        api = MagicMock()
        api.get_group_detail = AsyncMock()

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (0, 0)
        api.get_group_detail.assert_not_awaited()


class TestRoomNameBackflow:
    """群名回流 — 详情名与 hint 不同时 UPDATE rooms（binding-sync D1）。"""

    async def test_renamed_room_updates_rooms_table(self) -> None:
        """详情名（新）≠ hint（旧）: 触发 rooms UPDATE; 详情名空回退 hint 时不触发。"""
        session_factory, mocks = _make_mocks(
            [
                ("wr_renamed", "旧名（贝）群"),
                ("wr_same", "同名群"),
            ]
        )
        api = MagicMock()
        api.get_group_detail = AsyncMock(
            side_effect=[
                {"name": "新名（高）群", "member_list": [{"userid": "u1", "type": 2}]},
                {"name": "", "member_list": [{"userid": "u2", "type": 1}]},
            ]
        )

        with _apply_patches(mocks):
            synced, total = await sync_known_room_members(session_factory, api, "maiyun")

        assert (synced, total) == (2, 2)
        update_calls = [c for c in mocks["session"].execute.await_args_list if "UPDATE rooms" in str(c.args[0])]
        # 条件 UPDATE：改名群与 hint 回退群均发语句（未变化行零命中, 语义等价零写）
        assert len(update_calls) == 2
        renamed_params = update_calls[0].args[0].compile().params
        assert renamed_params.get("room_name") == "新名（高）群" and renamed_params.get("roomid_1") == "wr_renamed"
