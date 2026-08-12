#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_fetcher_sender_resolve.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: ChatFetcher._resolve_senders / sync_all_known_members 单元测试 — 批量查表 + 未命中整群补录 + 兜底
#        覆盖 session_factory 注入（按需开短 session，不复用常驻连接）

from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.repositories.wecom_user import WecomExternalUserRepository
from scheduler.chat_sync.fetcher import ChatFetcher

_TARGET_USERID = "maiyun"
_KNOWN_ROOMID = "wr_known_room"


def _mock_session_factory() -> Any:
    """
    构造 mock session 工厂: 调用返回 async context manager, ``__aenter__`` 返回 mock session。
    供 _resolve_senders / sync_all_known_members 内部 ``async with self._session_factory() as s`` 使用。

    :return: MagicMock 工厂, 附 ``.session`` 暴露所开 session 供断言(commit 调用等)
    :rtype: Any
    """
    # 不加 spec: repo 实例化时可能访问 session 任意属性, 纯 AsyncMock 对任意属性访问均返回 mock, 不会 AttributeError
    session = AsyncMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=session)
    cm.__aexit__ = AsyncMock(return_value=None)
    factory = MagicMock(return_value=cm)
    factory.session = session
    return factory


def _make_fetcher(
    session_factory: Optional[Any] = None,
    api: Optional[AsyncMock] = None,
    room_detail_cache: Optional[Dict[str, Any]] = None,
) -> ChatFetcher:
    """
    构造一个绕过 __init__ 的 ChatFetcher 实例

    :param session_factory: mock session 工厂(或 None 测无注入分支)
    :type session_factory: Optional[Any]
    :param api: 企微 REST API mock
    :type api: Optional[AsyncMock]
    :param room_detail_cache: 群详情缓存预置
    :type room_detail_cache: Optional[Dict[str, Any]]
    :return: 仅含目标方法所需状态的 ChatFetcher 实例
    :rtype: ChatFetcher
    """
    fetcher: ChatFetcher = object.__new__(ChatFetcher)
    fetcher._target_userid = _TARGET_USERID
    fetcher._known_roomids = {_KNOWN_ROOMID}
    fetcher._room_name_map = {_KNOWN_ROOMID: "测试群"}
    fetcher._room_detail_cache = room_detail_cache or {}
    fetcher._session_factory = session_factory
    fetcher._api = api
    fetcher._sdk = MagicMock()
    fetcher._decryptor = MagicMock()
    return fetcher


def _make_msg(from_user: str, roomid: str = _KNOWN_ROOMID) -> Dict[str, Any]:
    """
    构造一条解密后的消息 dict

    :param from_user: 发送人 userid
    :type from_user: str
    :param roomid: 群 id
    :type roomid: str
    :return: 解密消息字典
    :rtype: Dict[str, Any]
    """
    return {
        "msgid": "msg-1",
        "from": from_user,
        "from_user": from_user,
        "msgtype": "text",
        "roomid": roomid,
        "msgtime": 1_750_000_000_000,
    }


@pytest.fixture
def mock_api() -> AsyncMock:
    """Mock WeworkAPI"""
    return AsyncMock()


@pytest.fixture
def patched_repo(monkeypatch: pytest.MonkeyPatch) -> Dict[str, AsyncMock]:
    """
    patch WecomExternalUserRepository 的实例方法为 AsyncMock。
    _resolve_senders / sync_all_known_members 内部 ``WecomExternalUserRepository(s)`` 实例化后,
    这些方法即被替换, 无需关心传入的 session。

    :param monkeypatch: pytest monkeypatch fixture
    :type monkeypatch: pytest.MonkeyPatch
    :return: 方法名 → AsyncMock 的映射, 供测试配置 return_value 与断言
    :rtype: Dict[str, AsyncMock]
    """
    mocks: Dict[str, AsyncMock] = {
        "batch_get_by_wx_user_ids": AsyncMock(),
        "bulk_upsert_from_group": AsyncMock(),
        "ensure_placeholder": AsyncMock(),
    }
    for name, mock in mocks.items():
        monkeypatch.setattr(WecomExternalUserRepository, name, mock)
    return mocks


class TestResolveSenders:
    """_resolve_senders 批量解析发送者"""

    async def test_all_hit_no_api_call(self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock) -> None:
        """全部命中表记录时，不调 API"""
        user_a = MagicMock()
        user_a.configure_mock(name="用户A", user_type=2)
        user_b = MagicMock()
        user_b.configure_mock(name="用户B", user_type=3)
        patched_repo["batch_get_by_wx_user_ids"].return_value = {
            "user_a": user_a,
            "user_b": user_b,
        }
        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)

        msgs = [_make_msg("user_a"), _make_msg("user_b")]
        result = await fetcher._resolve_senders(msgs)

        assert len(result) == 2
        assert result["user_a"] == ("用户A", 2)
        assert result["user_b"] == ("用户B", 3)
        patched_repo["batch_get_by_wx_user_ids"].assert_called_once()
        mock_api.get_group_detail.assert_not_called()

    async def test_miss_triggers_group_detail(self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock) -> None:
        """未命中时调 get_group_detail 整群补录"""
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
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
        patched_repo["bulk_upsert_from_group"].return_value = {
            "new_user": new_user_mock,
            _TARGET_USERID: robot_mock,
        }

        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)
        msgs = [_make_msg("new_user")]
        result = await fetcher._resolve_senders(msgs)

        assert "new_user" in result
        assert result["new_user"] == ("新用户", 3)
        mock_api.get_group_detail.assert_called_once_with(chat_id=_KNOWN_ROOMID, need_name=1)
        patched_repo["bulk_upsert_from_group"].assert_called_once()

    async def test_same_roomid_only_called_once(self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock) -> None:
        """同 roomid 多条未命中消息只调一次 get_group_detail"""
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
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
        patched_repo["bulk_upsert_from_group"].return_value = {
            "user_x": user_x,
            "user_y": user_y,
        }

        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)
        msgs = [_make_msg("user_x"), _make_msg("user_y")]
        result = await fetcher._resolve_senders(msgs)

        assert len(result) == 2
        mock_api.get_group_detail.assert_called_once()  # 只调一次

    async def test_api_exception_fallback_type_4(self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock) -> None:
        """API 异常时未命中 from 退回 type=4，不中断"""
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
        mock_api.get_group_detail.side_effect = RuntimeError("API error")

        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)
        msgs = [_make_msg("error_user")]
        result = await fetcher._resolve_senders(msgs)

        assert "error_user" in result
        name, user_type = result["error_user"]
        assert user_type == 4
        assert name == "error_user"

    async def test_false_cached_room_no_api_call_fallback_type_4(
        self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock
    ) -> None:
        """roomid 群详情缓存为 False（非客户群/已解散/跨企业）时不调 get_group_detail，未命中发送者兜底 (uid, 4)"""
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
        factory = _mock_session_factory()
        fetcher = _make_fetcher(
            session_factory=factory,
            api=mock_api,
            room_detail_cache={_KNOWN_ROOMID: False},
        )

        msgs = [_make_msg("new_user")]
        result = await fetcher._resolve_senders(msgs)

        assert result["new_user"] == ("new_user", 4)
        mock_api.get_group_detail.assert_not_called()  # 缓存命中，不重复调失败 API
        patched_repo["bulk_upsert_from_group"].assert_not_called()

    async def test_sync_all_known_members_skips_false_cached_room(
        self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock
    ) -> None:
        """sync_all_known_members 对群详情缓存为 False 的群直接跳过，不调 API、不写 wecom_external_users"""
        mock_api.is_configured = True
        factory = _mock_session_factory()
        fetcher = _make_fetcher(
            session_factory=factory,
            api=mock_api,
            room_detail_cache={_KNOWN_ROOMID: False},
        )

        await fetcher.sync_all_known_members()

        mock_api.get_group_detail.assert_not_called()
        patched_repo["bulk_upsert_from_group"].assert_not_called()

    async def test_robot_priority_in_bulk_upsert(self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock) -> None:
        """整群补录时机器人优先于 member.type"""
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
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
        patched_repo["bulk_upsert_from_group"].return_value = {_TARGET_USERID: robot_mock}

        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)
        msgs = [_make_msg(_TARGET_USERID)]
        result = await fetcher._resolve_senders(msgs)

        assert _TARGET_USERID in result
        assert result[_TARGET_USERID] == ("机器人", 1)
        # 验证机器人优先
        call_kwargs = patched_repo["bulk_upsert_from_group"].call_args.kwargs
        assert "members" in call_kwargs
        assert call_kwargs["target_userid"] == _TARGET_USERID

    async def test_no_session_factory_returns_empty(self, mock_api: AsyncMock) -> None:
        """未注入 session_factory 时返回空 dict"""
        fetcher = _make_fetcher(session_factory=None, api=mock_api)
        msgs = [_make_msg("some_user")]
        result = await fetcher._resolve_senders(msgs)
        assert result == {}

    async def test_resolve_senders_opens_fresh_short_session(
        self, patched_repo: Dict[str, AsyncMock], mock_api: AsyncMock
    ) -> None:
        """根因回归: _resolve_senders 新开短 session(不复用常驻连接), 写操作显式 commit。

        防 SDK 长拉取阶段 idle 连接被对端回收(connection reset by peer)——每次解析都借新短连接。
        """
        patched_repo["batch_get_by_wx_user_ids"].return_value = {}
        mock_api.get_group_detail.return_value = {
            "name": "测试群",
            "member_list": [
                {
                    "userid": "new_user",
                    "type": 2,
                    "join_time": 1_700_000_000,
                    "name": "新用户",
                },
            ],
        }
        new_user_mock = MagicMock()
        new_user_mock.configure_mock(name="新用户", user_type=2)
        patched_repo["bulk_upsert_from_group"].return_value = {"new_user": new_user_mock}

        factory = _mock_session_factory()
        fetcher = _make_fetcher(session_factory=factory, api=mock_api)
        await fetcher._resolve_senders([_make_msg("new_user")])

        # 根因: 新开短 session, 不复用跨 SDK 长拉取的常驻连接
        factory.assert_called_once()
        # 写操作显式提交(短事务)
        factory.session.commit.assert_awaited_once()
