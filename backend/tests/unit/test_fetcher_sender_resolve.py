#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_fetcher_sender_resolve.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: ChatFetcher._resolve_senders 单元测试 — 批量查表 + 未命中整群补录 + 兜底

from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.wecom_user import WecomExternalUserRepository
from scheduler.chat_sync.fetcher import ChatFetcher

_TARGET_USERID = "maiyun"
_KNOWN_ROOMID = "wr_known_room"


@pytest.fixture
def mock_session() -> AsyncMock:
    """Mock AsyncSession"""
    return AsyncMock(spec=AsyncSession)


@pytest.fixture
def mock_api() -> AsyncMock:
    """Mock WeworkAPI"""
    api = AsyncMock()
    return api


@pytest.fixture
def mock_repo(mock_session: AsyncMock) -> MagicMock:
    """Mock WecomExternalUserRepository"""
    return MagicMock(spec=WecomExternalUserRepository)


def _make_fetcher(
    repo: Optional[WecomExternalUserRepository] = None,
    api: Optional[AsyncMock] = None,
    room_detail_cache: Optional[Dict[str, Any]] = None,
) -> ChatFetcher:
    """构造一个绕过 __init__ 的 ChatFetcher 实例"""
    fetcher: ChatFetcher = object.__new__(ChatFetcher)
    fetcher._target_userid = _TARGET_USERID
    fetcher._known_roomids = {_KNOWN_ROOMID}
    fetcher._room_name_map = {_KNOWN_ROOMID: "测试群"}
    fetcher._room_detail_cache = room_detail_cache or {}
    fetcher._user_repo = repo
    fetcher._api = api
    fetcher._sdk = MagicMock()
    fetcher._decryptor = MagicMock()
    return fetcher


def _make_msg(from_user: str, roomid: str = _KNOWN_ROOMID) -> Dict[str, Any]:
    return {
        "msgid": "msg-1",
        "from": from_user,
        "from_user": from_user,
        "msgtype": "text",
        "roomid": roomid,
        "msgtime": 1_750_000_000_000,
    }


class TestResolveSenders:
    """_resolve_senders 批量解析发送者"""

    async def test_all_hit_no_api_call(self, mock_repo: MagicMock, mock_api: AsyncMock) -> None:
        """全部命中表记录时，不调 API"""
        user_a = MagicMock()
        user_a.configure_mock(name="用户A", user_type=2)
        user_b = MagicMock()
        user_b.configure_mock(name="用户B", user_type=3)
        mock_repo.batch_get_by_wx_user_ids.return_value = {
            "user_a": user_a,
            "user_b": user_b,
        }
        fetcher = _make_fetcher(repo=mock_repo, api=mock_api)

        msgs = [_make_msg("user_a"), _make_msg("user_b")]
        result = await fetcher._resolve_senders(msgs)

        assert len(result) == 2
        assert result["user_a"] == ("用户A", 2)
        assert result["user_b"] == ("用户B", 3)
        mock_repo.batch_get_by_wx_user_ids.assert_called_once()
        mock_api.get_group_detail.assert_not_called()

    async def test_miss_triggers_group_detail(self, mock_repo: MagicMock, mock_api: AsyncMock) -> None:
        """未命中时调 get_group_detail 整群补录"""
        mock_repo.batch_get_by_wx_user_ids.return_value = {}
        mock_api.get_group_detail.return_value = {
            "name": "测试群",
            "member_list": [
                {
                    "userid": "new_user",
                    "type": 2,
                    "join_time": 1_700_000_000,
                    "name": "新用户",
                },
                {
                    "userid": _TARGET_USERID,
                    "type": 1,
                    "join_time": 1_700_000_000,
                    "name": "机器人",
                },
            ],
        }
        new_user_mock = MagicMock()
        new_user_mock.configure_mock(name="新用户", user_type=3)
        robot_mock = MagicMock()
        robot_mock.configure_mock(name="机器人", user_type=1)
        mock_repo.bulk_upsert_from_group.return_value = {
            "new_user": new_user_mock,
            _TARGET_USERID: robot_mock,
        }

        fetcher = _make_fetcher(repo=mock_repo, api=mock_api)
        msgs = [_make_msg("new_user")]
        result = await fetcher._resolve_senders(msgs)

        assert "new_user" in result
        assert result["new_user"] == ("新用户", 3)
        mock_api.get_group_detail.assert_called_once_with(chat_id=_KNOWN_ROOMID, need_name=1)
        mock_repo.bulk_upsert_from_group.assert_called_once()

    async def test_same_roomid_only_called_once(self, mock_repo: MagicMock, mock_api: AsyncMock) -> None:
        """同 roomid 多条未命中消息只调一次 get_group_detail"""
        mock_repo.batch_get_by_wx_user_ids.return_value = {}
        mock_api.get_group_detail.return_value = {
            "name": "测试群",
            "member_list": [
                {
                    "userid": "user_x",
                    "type": 2,
                    "join_time": 1_700_000_000,
                    "name": "用户X",
                },
                {
                    "userid": "user_y",
                    "type": 2,
                    "join_time": 1_700_000_000,
                    "name": "用户Y",
                },
            ],
        }
        user_x = MagicMock()
        user_x.configure_mock(name="用户X", user_type=3)
        user_y = MagicMock()
        user_y.configure_mock(name="用户Y", user_type=3)
        mock_repo.bulk_upsert_from_group.return_value = {
            "user_x": user_x,
            "user_y": user_y,
        }

        fetcher = _make_fetcher(repo=mock_repo, api=mock_api)
        msgs = [_make_msg("user_x"), _make_msg("user_y")]
        result = await fetcher._resolve_senders(msgs)

        assert len(result) == 2
        mock_api.get_group_detail.assert_called_once()  # 只调一次

    async def test_api_exception_fallback_type_4(self, mock_repo: MagicMock, mock_api: AsyncMock) -> None:
        """API 异常时未命中 from 退回 type=4，不中断"""
        mock_repo.batch_get_by_wx_user_ids.return_value = {}
        mock_api.get_group_detail.side_effect = RuntimeError("API error")

        fetcher = _make_fetcher(repo=mock_repo, api=mock_api)
        msgs = [_make_msg("error_user")]
        result = await fetcher._resolve_senders(msgs)

        assert "error_user" in result
        name, user_type = result["error_user"]
        assert user_type == 4
        assert name == "error_user"

    async def test_false_cached_room_no_api_call_fallback_type_4(
        self, mock_repo: MagicMock, mock_api: AsyncMock
    ) -> None:
        """roomid 群详情缓存为 False（非客户群/已解散/跨企业）时不调 get_group_detail，未命中发送者兜底 (uid, 4)"""
        mock_repo.batch_get_by_wx_user_ids.return_value = {}
        fetcher = _make_fetcher(
            repo=mock_repo,
            api=mock_api,
            room_detail_cache={_KNOWN_ROOMID: False},
        )

        msgs = [_make_msg("new_user")]
        result = await fetcher._resolve_senders(msgs)

        assert result["new_user"] == ("new_user", 4)
        mock_api.get_group_detail.assert_not_called()  # 缓存命中，不重复调失败 API
        mock_repo.bulk_upsert_from_group.assert_not_called()

    async def test_sync_all_known_members_skips_false_cached_room(
        self, mock_repo: MagicMock, mock_api: AsyncMock
    ) -> None:
        """sync_all_known_members 对群详情缓存为 False 的群直接跳过，不调 API、不写 wecom_external_users"""
        mock_api.is_configured = True
        fetcher = _make_fetcher(
            repo=mock_repo,
            api=mock_api,
            room_detail_cache={_KNOWN_ROOMID: False},
        )

        await fetcher.sync_all_known_members()

        mock_api.get_group_detail.assert_not_called()
        mock_repo.bulk_upsert_from_group.assert_not_called()

    async def test_robot_priority_in_bulk_upsert(self, mock_repo: MagicMock, mock_api: AsyncMock) -> None:
        """整群补录时机器人优先于 member.type"""
        mock_repo.batch_get_by_wx_user_ids.return_value = {}
        mock_api.get_group_detail.return_value = {
            "name": "测试群",
            "member_list": [
                {
                    "userid": _TARGET_USERID,
                    "type": 1,
                    "join_time": 1_700_000_000,
                    "name": "机器人",
                },
            ],
        }
        robot_mock = MagicMock()
        robot_mock.configure_mock(name="机器人", user_type=1)
        mock_repo.bulk_upsert_from_group.return_value = {
            _TARGET_USERID: robot_mock,
        }

        fetcher = _make_fetcher(repo=mock_repo, api=mock_api)
        msgs = [_make_msg(_TARGET_USERID)]
        result = await fetcher._resolve_senders(msgs)

        assert _TARGET_USERID in result
        assert result[_TARGET_USERID] == ("机器人", 1)
        # 验证机器人优先
        call_kwargs = mock_repo.bulk_upsert_from_group.call_args.kwargs
        assert "members" in call_kwargs
        assert call_kwargs["target_userid"] == _TARGET_USERID

    async def test_no_session_returns_empty(self, mock_api: AsyncMock) -> None:
        """未注入 session 时返回空 dict"""
        fetcher = _make_fetcher(repo=None, api=mock_api)
        msgs = [_make_msg("some_user")]
        result = await fetcher._resolve_senders(msgs)
        assert result == {}
