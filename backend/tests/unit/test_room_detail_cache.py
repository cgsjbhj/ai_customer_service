#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_room_detail_cache.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 单测 — 群详情 Redis 跨轮缓存（编码往返 / TTL / 异常降级）与 ChatFetcher._get_room_detail 逐级回填

import json
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, patch

from scheduler.chat_sync.fetcher import ChatFetcher
from scheduler.chat_sync.room_detail_cache import KEY_PREFIX, RoomDetailCache


def _build_fetcher(
    api: MagicMock,
    redis_cache: Any = None,
) -> ChatFetcher:
    """
    构造仅用于群详情缓存测试的 ChatFetcher（SDK/解密器为哑对象）。

    :param api: 企微 API mock（get_group_detail 为 AsyncMock）
    :type api: MagicMock
    :param redis_cache: 注入的跨轮缓存（None 表示不启用二级缓存）
    :type redis_cache: Any
    :return: ChatFetcher 实例
    :rtype: ChatFetcher
    """
    return ChatFetcher(
        sdk=MagicMock(),
        decryptor=MagicMock(),
        api=api,
        target_userid="maiyun",
        room_detail_cache=redis_cache,
    )


class TestRoomDetailCache:
    """RoomDetailCache — Redis 编码往返与异常降级"""

    async def test_dict_roundtrip_with_ttl(self) -> None:
        """dict 详情 JSON 往返，写缓存携带配置 TTL"""
        detail: Dict[str, Any] = {"name": "客户群A", "member_list": [{"userid": "u1"}]}
        fake_redis = AsyncMock()
        fake_redis.get = AsyncMock(return_value=json.dumps(detail, ensure_ascii=False))
        with patch("scheduler.chat_sync.room_detail_cache.get_redis_client", new=AsyncMock(return_value=fake_redis)):
            cache = RoomDetailCache()
            assert await cache.get("wr_1") == detail
            await cache.set("wr_1", detail)
        assert fake_redis.set.call_args.kwargs["ex"] == 86400
        assert fake_redis.set.call_args.args[0] == f"{KEY_PREFIX}wr_1"

    async def test_false_sentinel_roundtrip(self) -> None:
        """False（非客户群等失败结果）以哨兵写入并还原为 False"""
        fake_redis = AsyncMock()
        with patch("scheduler.chat_sync.room_detail_cache.get_redis_client", new=AsyncMock(return_value=fake_redis)):
            cache = RoomDetailCache()
            await cache.set("wr_2", False)
        assert fake_redis.set.call_args.args[0] == f"{KEY_PREFIX}wr_2"
        assert fake_redis.set.call_args.args[1] == "__false__"

        fake_redis.get = AsyncMock(return_value="__false__")
        with patch("scheduler.chat_sync.room_detail_cache.get_redis_client", new=AsyncMock(return_value=fake_redis)):
            assert await RoomDetailCache().get("wr_2") is False

    async def test_miss_and_corruption_return_none(self) -> None:
        """未命中（None）与值损坏（非 JSON / 非 dict）均返回 None 视为未命中"""
        fake_redis = AsyncMock()
        fake_redis.get = AsyncMock(side_effect=[None, "not-json", json.dumps([1, 2])])
        with patch("scheduler.chat_sync.room_detail_cache.get_redis_client", new=AsyncMock(return_value=fake_redis)):
            cache = RoomDetailCache()
            assert await cache.get("wr_3") is None
            assert await cache.get("wr_3") is None
            assert await cache.get("wr_3") is None

    async def test_redis_errors_do_not_raise(self) -> None:
        """读写异常不向上抛：读视为未命中、写仅告警"""
        broken = AsyncMock()
        broken.get = AsyncMock(side_effect=ConnectionError("down"))
        broken.set = AsyncMock(side_effect=ConnectionError("down"))
        with patch("scheduler.chat_sync.room_detail_cache.get_redis_client", new=AsyncMock(return_value=broken)):
            cache = RoomDetailCache()
            assert await cache.get("wr_4") is None
            await cache.set("wr_4", {"name": "x"})  # 不抛即通过


class TestFetcherGetRoomDetail:
    """ChatFetcher._get_room_detail — 进程内缓存 → Redis 缓存 → API 逐级回填"""

    async def test_memory_cache_hit_skips_api_and_redis(self) -> None:
        """进程内缓存命中时不调 API、不读 Redis"""
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value={"name": "A"})
        cache = MagicMock()
        cache.get = AsyncMock(return_value=None)
        fetcher = _build_fetcher(api, redis_cache=cache)
        fetcher._room_detail_cache["wr_1"] = {"name": "cached"}

        with patch("scheduler.chat_sync.fetcher.asyncio.sleep", new=AsyncMock()):
            detail = await fetcher._get_room_detail("wr_1")

        assert detail == {"name": "cached"}
        api.get_group_detail.assert_not_awaited()
        cache.get.assert_not_awaited()

    async def test_redis_cache_hit_skips_api(self) -> None:
        """Redis 跨轮缓存命中时不调 API，并回填进程内缓存"""
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value={"name": "fresh"})
        cache = MagicMock()
        cache.get = AsyncMock(return_value={"name": "yesterday"})
        cache.set = AsyncMock()
        fetcher = _build_fetcher(api, redis_cache=cache)

        with patch("scheduler.chat_sync.fetcher.asyncio.sleep", new=AsyncMock()):
            detail = await fetcher._get_room_detail("wr_2")

        assert detail == {"name": "yesterday"}
        api.get_group_detail.assert_not_awaited()
        assert fetcher._room_detail_cache["wr_2"] == {"name": "yesterday"}

    async def test_miss_calls_api_and_backfills_both_caches(self) -> None:
        """两级缓存均未命中时调 API，并回填 Redis 与进程内缓存"""
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value={"name": "api"})
        cache = MagicMock()
        cache.get = AsyncMock(return_value=None)
        cache.set = AsyncMock()
        fetcher = _build_fetcher(api, redis_cache=cache)

        with patch("scheduler.chat_sync.fetcher.asyncio.sleep", new=AsyncMock()) as sleep_mock:
            detail = await fetcher._get_room_detail("wr_3")

        assert detail == {"name": "api"}
        api.get_group_detail.assert_awaited_once_with(chat_id="wr_3", need_name=1)
        cache.set.assert_awaited_once_with("wr_3", {"name": "api"})
        sleep_mock.assert_awaited_once()  # 限频仅发生在实际调用后
        assert fetcher._room_detail_cache["wr_3"] == {"name": "api"}

    async def test_api_exception_degrades_to_false_and_cached(self) -> None:
        """API 异常降级为 False，且 False 同样写入两级缓存（跨轮不重复调用失败接口）"""
        api = MagicMock()
        api.get_group_detail = AsyncMock(side_effect=RuntimeError("boom"))
        cache = MagicMock()
        cache.get = AsyncMock(return_value=None)
        cache.set = AsyncMock()
        fetcher = _build_fetcher(api, redis_cache=cache)

        with patch("scheduler.chat_sync.fetcher.asyncio.sleep", new=AsyncMock()):
            detail = await fetcher._get_room_detail("wr_4")

        assert detail is False
        cache.set.assert_awaited_once_with("wr_4", False)
        assert fetcher._room_detail_cache["wr_4"] is False

    async def test_without_redis_cache_still_works(self) -> None:
        """未注入跨轮缓存时退化为仅进程内缓存，行为不变"""
        api = MagicMock()
        api.get_group_detail = AsyncMock(return_value=False)
        fetcher = _build_fetcher(api, redis_cache=None)

        with patch("scheduler.chat_sync.fetcher.asyncio.sleep", new=AsyncMock()):
            detail = await fetcher._get_room_detail("wr_5")

        assert detail is False
        assert fetcher._room_detail_cache["wr_5"] is False
