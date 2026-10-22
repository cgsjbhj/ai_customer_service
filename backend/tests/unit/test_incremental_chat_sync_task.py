#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_incremental_chat_sync_task.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 增量采集任务编排（持久化后发布事件 / 收尾翻尾 / 不调全量成员同步 / 零消息轮仍翻尾）

from datetime import date
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scheduler.chat_sync.sync_task import incremental_chat_sync
from scheduler.runner import TaskContext
from utils.time_utils import today_cst

_BATCH: Dict[date, List[Dict[str, Any]]] = {
    date(2026, 10, 15): [
        {"msgid": "m1", "roomid": "wr_a", "room_name": "群A", "msgtype": "text", "msgtime": 1760000000000}
    ]
}


def _build_task_patches(monkeypatch: pytest.MonkeyPatch, with_messages: bool) -> Dict[str, Any]:
    """
    构造增量采集任务的依赖 mock 并打补丁。

    :param monkeypatch: pytest monkeypatch
    :type monkeypatch: pytest.MonkeyPatch
    :param with_messages: True 时 fetch_day 产出一批消息；False 时零消息
    :type with_messages: bool
    :return: 供断言的实例字典
    :rtype: Dict[str, Any]
    """
    for key, value in {
        "WEWORK_CORPID": "corp",
        "WEWORK_CONTACT_SECRET": "cs",
        "WEWORK_CORP_SECRET": "ps",
        "WEWORK_RSA_PRIVATE_KEY_PATH": "/tmp/key.pem",
        "WEWORK_SDK_LIB_PATH": "/tmp/lib.so",
        "WEWORK_TARGET_USERID": "maiyun",
    }.items():
        monkeypatch.setenv(key, value)

    sdk_instance = MagicMock()
    sdk_instance.load.return_value = True
    sdk_instance.init_sdk.return_value = 0
    sdk_instance.is_available = True
    SDKManager = MagicMock(return_value=sdk_instance)

    rsa_instance = MagicMock()
    RSADecryptor = MagicMock(return_value=rsa_instance)

    api_instance = MagicMock()
    api_instance.is_configured = True
    api_instance.close = AsyncMock()
    WeworkAPI = MagicMock(return_value=api_instance)

    async def _fetch_day(last_seq: int):
        if with_messages:
            yield _BATCH, 123

    fetcher_instance = MagicMock()
    fetcher_instance.fetch_day = MagicMock(return_value=_fetch_day(0))
    fetcher_instance.sync_all_known_members = AsyncMock()  # 已删除的方法，若被调用测试即失败
    ChatFetcher = MagicMock(return_value=fetcher_instance)

    persister_instance = MagicMock()
    persister_instance.persist_by_date = AsyncMock(return_value={date(2026, 10, 15): 1})
    ChatPersister = MagicMock(return_value=persister_instance)

    publisher_instance = MagicMock()
    publisher_instance.publish_batch = AsyncMock(return_value=1)
    publisher_instance.close = AsyncMock()
    IncrementPublisher = MagicMock(return_value=publisher_instance)

    tracker_instance = MagicMock()
    tracker_instance.get_last_seq = AsyncMock(return_value=100)
    tracker_instance.flip_past_dates_to_success = AsyncMock(return_value=2)
    CollectionTrackerRepository = MagicMock(return_value=tracker_instance)

    session_factory = MagicMock()

    mocks: Dict[str, Any] = {
        "sdk": sdk_instance,
        "api": api_instance,
        "fetcher": fetcher_instance,
        "persister": persister_instance,
        "publisher": publisher_instance,
        "tracker": tracker_instance,
        "session_factory": session_factory,
        "resolve_image_metas": AsyncMock(return_value={}),
    }
    for name, target in {
        "SDKManager": SDKManager,
        "RSADecryptor": RSADecryptor,
        "WeworkAPI": WeworkAPI,
        "ChatFetcher": ChatFetcher,
        "ChatPersister": ChatPersister,
        "IncrementPublisher": IncrementPublisher,
        "CollectionTrackerRepository": CollectionTrackerRepository,
        "AsyncSessionLocal": session_factory,
        "_resolve_image_metas": mocks["resolve_image_metas"],
        "RoomDetailCache": MagicMock(),
    }.items():
        monkeypatch.setattr(f"scheduler.chat_sync.sync_task.{name}", target)
    return mocks


async def test_task_persists_publishes_then_flips(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    有消息轮：逐批「持久化 → 发布事件」，收尾执行翻尾（历史 partial → success）。
    """
    mocks = _build_task_patches(monkeypatch, with_messages=True)

    await incremental_chat_sync(TaskContext(db=None))

    mocks["persister"].persist_by_date.assert_awaited_once()
    publish_args = mocks["publisher"].publish_batch.call_args
    assert publish_args.args[0] == _BATCH
    assert publish_args.args[1] == 123
    mocks["tracker"].flip_past_dates_to_success.assert_awaited_once_with(today_cst())
    mocks["fetcher"].sync_all_known_members.assert_not_awaited()  # 采集轮不做全量成员同步
    mocks["publisher"].close.assert_awaited_once()
    mocks["api"].close.assert_awaited_once()


async def test_task_zero_message_round_still_flips(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    零消息轮：不发布任何事件，但翻尾步骤仍执行（静默日跨日翻转保证）。
    """
    mocks = _build_task_patches(monkeypatch, with_messages=False)

    await incremental_chat_sync(TaskContext(db=None))

    mocks["persister"].persist_by_date.assert_not_awaited()
    mocks["publisher"].publish_batch.assert_not_awaited()
    mocks["tracker"].flip_past_dates_to_success.assert_awaited_once_with(today_cst())


async def test_task_config_missing_skips_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    配置缺失（WEWORK_CORPID 空）时直接跳过：不初始化依赖、不翻尾。
    """
    monkeypatch.delenv("WEWORK_CORPID", raising=False)

    with patch("scheduler.chat_sync.sync_task.SDKManager") as SDKManager:
        await incremental_chat_sync(TaskContext(db=None))
        SDKManager.assert_not_called()
