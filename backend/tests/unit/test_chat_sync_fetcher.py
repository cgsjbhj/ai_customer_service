#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_sync_fetcher.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: ChatFetcher._group_by_date 单元测试 — 聚焦 sender_type 发送者类型标记判定

from datetime import date
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

from scheduler.chat_sync.fetcher import ChatFetcher

# 测试用目标机器人账号
_TARGET_USERID = "maiyun"
# 已知群 roomid（模拟机器人所在的群）
_KNOWN_ROOMID = "wrxxxxxx"
_ROOM_NAME = "测试群"


def _make_fetcher(api: Optional[AsyncMock] = None) -> ChatFetcher:
    """
    构造一个绕过 __init__ 的 ChatFetcher 实例，仅设置目标方法依赖的属性

    :param api: 企微 REST API mock（_ensure_known_rooms 等群详情依赖）
    :type api: Optional[AsyncMock]
    :return: 仅含目标方法所需状态的 ChatFetcher 实例
    :rtype: ChatFetcher
    """
    fetcher: ChatFetcher = object.__new__(ChatFetcher)
    fetcher._target_userid = _TARGET_USERID
    fetcher._known_roomids = {_KNOWN_ROOMID}
    fetcher._room_name_map = {_KNOWN_ROOMID: _ROOM_NAME}
    fetcher._room_detail_cache = {}
    fetcher._api = api
    fetcher._sdk = MagicMock()
    fetcher._decryptor = MagicMock()
    fetcher._session_factory = None
    return fetcher


def _make_msg(
    from_user: str,
    msgtype: str = "text",
    roomid: str = _KNOWN_ROOMID,
    msgtime: int = 1_750_000_000_000,
) -> Dict[str, Any]:
    """
    构造一条解密后的消息 dict（模拟 MessageDecryptor.decrypt_raw_item 的输出）

    :param from_user: 发送人 userid（对应企微消息的 from 字段）
    :param msgtype: 消息类型（text/image 会被保留）
    :param roomid: 群 id
    :param msgtime: 消息时间戳（毫秒级）
    :return: 解密消息字典
    :rtype: Dict[str, Any]
    """
    msg: Dict[str, Any] = {
        "msgid": "msg-1",
        "from": from_user,
        "msgtype": msgtype,
        "roomid": roomid,
        "msgtime": msgtime,
    }
    if msgtype == "text":
        msg["text"] = {"content": "hello"}
    elif msgtype == "image":
        msg["image"] = {"sdkfileid": "sfid-1"}
    else:
        # 非 text/image 类型需要有子对象数据，否则 extract_content 序列化时为空
        msg[msgtype] = {"_type": msgtype}
    return msg


class TestSenderTypeMarking:
    """_group_by_date — sender_type 发送者类型标记判定"""

    def test_bot_message_when_from_equals_target_userid(self) -> None:
        """from_user == 目标机器人账号时 sender_type == 1 (机器人)"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID)], sender_map=None)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 1

    def test_user_message_when_from_is_other_userid(self) -> None:
        """from_user 为其他 userid 且 sender_map 无记录时 sender_type == 4 (未知)"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user="some_customer_001")], sender_map=None)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 4

    def test_user_message_when_from_is_empty(self) -> None:
        """from_user 为空字符串时 sender_type == 4 (未知)"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user="")], sender_map=None)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 4

    def test_user_message_when_from_missing(self) -> None:
        """from 字段缺失时（_format 输出 from_user=''）sender_type == 4"""
        fetcher = _make_fetcher()
        msg = _make_msg(from_user="")
        # 移除 from 键模拟字段缺失
        msg.pop("from", None)
        result = fetcher._group_by_date([msg], sender_map=None)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 4

    def test_user_message_with_sender_map_match_type_2(self) -> None:
        """from_user 在 sender_map 中 user_type=2 时 sender_type == 2 (员工)，from_user_name 为名称"""
        fetcher = _make_fetcher()
        sender_map = {"some_customer_001": ("张三", 2)}
        result = fetcher._group_by_date([_make_msg(from_user="some_customer_001")], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 2
        assert msgs[0]["from_user_name"] == "张三"
        assert "from" not in msgs[0]  # from 保持原样，不被设置

    def test_user_message_with_sender_map_match_type_3(self) -> None:
        """from_user 在 sender_map 中 user_type=3 时 sender_type == 3 (客户)，from_user_name 为名称"""
        fetcher = _make_fetcher()
        sender_map = {"customer_b": ("广东兴邦", 3)}
        result = fetcher._group_by_date([_make_msg(from_user="customer_b")], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 3
        assert msgs[0]["from_user_name"] == "广东兴邦"

    def test_bot_priority_over_sender_map(self) -> None:
        """from_user == target_userid 时 sender_type=1 (机器人) 即使 sender_map 记录 type=2"""
        fetcher = _make_fetcher()
        sender_map = {_TARGET_USERID: ("机器人", 2)}
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID)], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 1
        assert msgs[0]["from_user_name"] == "机器人"

    def test_from_user_preserved(self) -> None:
        """from_user 原始 userid 保持不变"""
        fetcher = _make_fetcher()
        sender_map = {"some_user": ("名称", 2)}
        result = fetcher._group_by_date([_make_msg(from_user="some_user")], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert msgs[0]["from_user"] == "some_user"

    def test_from_field_not_set_when_no_sender_map(self) -> None:
        """sender_map 缺失时 from_user_name 兜底为 userid，from 不被设置"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user="some_user")], sender_map=None)

        msgs: List[Dict[str, Any]] = result.get(date(2025, 6, 15), [])
        assert "from" not in msgs[0]
        assert msgs[0]["from_user_name"] == "some_user"

    def test_mixed_senders_in_same_group_both_marked(self) -> None:
        """同一群同一天混合 bot 与 user 消息，各自正确标记"""
        fetcher = _make_fetcher()
        sender_map = {"customer_a": ("客户A", 3)}
        result = fetcher._group_by_date(
            [
                _make_msg(from_user=_TARGET_USERID),
                _make_msg(from_user="customer_a"),
            ],
            sender_map=sender_map,
        )

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 2
        types = {m["sender_type"] for m in msgs}
        assert types == {1, 3}


class TestGroupByDateFiltering:
    """_group_by_date — 过滤逻辑（丢弃的消息不产生 sender_type）"""

    def test_non_known_room_message_is_kept(self) -> None:
        """roomid 不在 _known_roomids（非客户群/内部群）时消息仍保留，room_name 为空"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, roomid="wr_unknown")])

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 1
        assert msgs[0]["room_name"] == ""

    def test_non_customer_room_message_sender_type_downgraded_to_4(self) -> None:
        """非客户群 roomid（群详情缓存为 False，含 D5 异常路径缓存）消息仍保留，room_name 空、sender_type 降级为 4"""
        fetcher = _make_fetcher()
        # D5：get_group_detail 返回 False（90501/49008/92002）或抛异常均统一缓存 False
        fetcher._room_detail_cache = {"wr_non_customer": False}
        result = fetcher._group_by_date(
            [_make_msg(from_user="some_customer", roomid="wr_non_customer")],
            sender_map=None,
        )

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 1
        assert msgs[0]["room_name"] == ""
        assert msgs[0]["sender_type"] == 4

    def test_unknown_msgtype_is_kept(self) -> None:
        """未知 msgtype 消息保留，content 为子对象 JSON 序列化字符串"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, msgtype="emoji")])

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 1
        assert msgs[0]["msgtype"] == "emoji"
        assert msgs[0]["content"] == '{"_type": "emoji"}'
        assert msgs[0]["sender_type"] == 1

    def test_single_chat_message_with_empty_roomid_is_dropped(self) -> None:
        """单聊消息（roomid 为空字符串）不进入结果：_format 必填校验排除"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, roomid="")])

        assert result == {}

    def test_image_message_gets_sender_type(self) -> None:
        """image 消息（允许类型）正常保留并带 sender_type=1 (机器人)"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, msgtype="image")], sender_map=None)

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 1
        assert msgs[0]["sender_type"] == 1


class TestSenderTypePersistedShape:
    """_group_by_date — sender_type 随 formatted 写入结果，可被 persister 透传"""

    def test_formatted_carries_sender_type_and_room_name(self) -> None:
        """保留的消息对象同时含 sender_type 与 room_name，结构可供 persister 透传落库"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID)], sender_map=None)

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert msgs[0]["sender_type"] == 1
        assert msgs[0]["room_name"] == _ROOM_NAME
        # 关键持久化字段仍在
        assert msgs[0]["msgid"] == "msg-1"
        assert msgs[0]["from_user"] == _TARGET_USERID

    def test_mixed_senders_in_same_group_both_marked(self) -> None:
        """同一群同一天混合 bot 与 other 消息，各自正确标记整数类型"""
        fetcher = _make_fetcher()
        sender_map = {"customer_a": ("客户A", 3)}
        result = fetcher._group_by_date(
            [
                _make_msg(from_user=_TARGET_USERID),
                _make_msg(from_user="customer_a"),
            ],
            sender_map=sender_map,
        )

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert len(msgs) == 2
        types = {m["sender_type"] for m in msgs}
        assert types == {1, 3}


class TestFromUserName:
    """_group_by_date — from_user_name 字段写入"""

    def test_from_user_name_equals_from_when_sender_map_match(self) -> None:
        """sender_map 命中时 from_user_name 等于解析后的名称"""
        fetcher = _make_fetcher()
        sender_map = {"customer_a": ("客户A", 3)}
        result = fetcher._group_by_date([_make_msg(from_user="customer_a")], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert msgs[0]["from_user_name"] == "客户A"
        assert msgs[0]["from_user"] == "customer_a"  # 原始 userid 不变

    def test_from_user_name_for_bot_message(self) -> None:
        """机器人消息时 from_user_name 等于机器人名称"""
        fetcher = _make_fetcher()
        sender_map = {_TARGET_USERID: ("接单助理6号", 1)}
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID)], sender_map=sender_map)

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert msgs[0]["from_user_name"] == "接单助理6号"

    def test_from_user_name_fallback_when_no_sender_map(self) -> None:
        """sender_map 缺失时 from_user_name 兜底为 userid"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user="unknown_user")], sender_map=None)

        msgs: List[Dict[str, Any]] = next(iter(result.values()))
        assert msgs[0]["from_user_name"] == "unknown_user"

    def test_from_user_name_for_various_senders(self) -> None:
        """不同发送者的 from_user_name 均正确，from 不被设置"""
        fetcher = _make_fetcher()
        sender_map = {"user_a": ("赵云", 2), _TARGET_USERID: ("机器人", 1)}
        result = fetcher._group_by_date(
            [
                _make_msg(from_user="user_a"),
                _make_msg(from_user=_TARGET_USERID),
                _make_msg(from_user="unknown"),
            ],
            sender_map=sender_map,
        )

        for msgs in result.values():
            for msg in msgs:
                if msg["from_user"] == "user_a":
                    assert msg["from_user_name"] == "赵云"
                elif msg["from_user"] == _TARGET_USERID:
                    assert msg["from_user_name"] == "机器人"
                elif msg["from_user"] == "unknown":
                    assert msg["from_user_name"] == "unknown"
                assert "from" not in msg  # from 始终不被设置


class TestEnsureKnownRooms:
    """_ensure_known_rooms — 群元数据解析（D2/D5：dict 或 False 统一缓存，异常也缓存 False）"""

    async def test_group_detail_success_caches_and_fills_name(self) -> None:
        """get_group_detail 返回 dict：roomid 计入 _known_roomids，缓存 dict，_room_name_map 回填群名"""
        api = AsyncMock()
        api.get_group_detail.return_value = {
            "name": "外部客户群",
            "member_list": [
                {
                    "userid": "wm1_x",
                    "type": 2,
                    "join_time": 1_700_000_000,
                    "name": "客户甲",
                },
            ],
        }
        fetcher = _make_fetcher(api=api)
        fetcher._known_roomids = set()
        fetcher._room_name_map = {}

        await fetcher._ensure_known_rooms([_make_msg(from_user=_TARGET_USERID, roomid="wr_new_room")])

        assert "wr_new_room" in fetcher._known_roomids
        assert fetcher._room_detail_cache["wr_new_room"] == api.get_group_detail.return_value
        assert fetcher._room_name_map["wr_new_room"] == "外部客户群"
        api.get_group_detail.assert_called_once_with(chat_id="wr_new_room", need_name=1)

    async def test_group_detail_false_caches_false_and_keeps_roomid(self) -> None:
        """get_group_detail 返回 False（非客户群 90501 等）：roomid 仍在 _known_roomids，缓存 False"""
        api = AsyncMock()
        api.get_group_detail.return_value = False
        fetcher = _make_fetcher(api=api)
        fetcher._known_roomids = set()
        fetcher._room_name_map = {}

        await fetcher._ensure_known_rooms([_make_msg(from_user=_TARGET_USERID, roomid="wr_non_customer")])

        assert "wr_non_customer" in fetcher._known_roomids
        assert fetcher._room_detail_cache["wr_non_customer"] is False
        assert "wr_non_customer" not in fetcher._room_name_map

    async def test_group_detail_exception_caches_false_and_calls_once(self) -> None:
        """D5：get_group_detail 抛异常 → 同样缓存 False、roomid 保留，且只调一次 API"""
        api = AsyncMock()
        api.get_group_detail.side_effect = RuntimeError("API error")
        fetcher = _make_fetcher(api=api)
        fetcher._known_roomids = set()
        fetcher._room_name_map = {}

        await fetcher._ensure_known_rooms([_make_msg(from_user=_TARGET_USERID, roomid="wr_exception")])

        assert "wr_exception" in fetcher._known_roomids
        assert fetcher._room_detail_cache["wr_exception"] is False
        api.get_group_detail.assert_called_once_with(chat_id="wr_exception", need_name=1)

    async def test_already_cached_room_does_not_call_api_again(self) -> None:
        """已缓存的 roomid（含 False）不再调 get_group_detail（D2 去重/D5 不为失败群重复调失败 API）"""
        api = AsyncMock()
        fetcher = _make_fetcher(api=api)
        fetcher._known_roomids = set()
        fetcher._room_name_map = {}
        fetcher._room_detail_cache = {"wr_cached": False}

        await fetcher._ensure_known_rooms([_make_msg(from_user=_TARGET_USERID, roomid="wr_cached")])

        assert "wr_cached" in fetcher._known_roomids
        assert fetcher._room_detail_cache["wr_cached"] is False
        api.get_group_detail.assert_not_called()


class TestGroupByDateTimezone:
    """_group_by_date — 东八区归日覆盖（不依赖服务器本地时区）"""

    def test_cst_dawn_message_belong_to_cst_date(self) -> None:
        """
        东八区凌晨 00:30 的消息归入当天（东八区日期），即使服务器/容器跑在 UTC。
        msgtime = 2026-08-12 00:30:00 CST = 2026-08-11 16:30:00 UTC
        若按 UTC 归日会错判为 08-11，固定东八区后正确归入 08-12。
        """
        fetcher = _make_fetcher()
        # 2026-08-12 00:30:00 CST 对应的毫秒时间戳
        msgtime_cst_dawn = 1786465800000
        msg = _make_msg(from_user=_TARGET_USERID, msgtime=msgtime_cst_dawn)

        result = fetcher._group_by_date([msg], sender_map=None)

        assert date(2026, 8, 12) in result
        assert date(2026, 8, 11) not in result

    def test_utc_dawn_message_crosses_date_only_by_cst(self) -> None:
        """
        服务器 UTC 下，UTC 16:00（= CST 次日 00:00）的消息按东八区归入次日。
        msgtime = 2026-08-11 16:00:00 UTC = 2026-08-12 00:00:00 CST → 归 08-12。
        """
        fetcher = _make_fetcher()
        # 2026-08-11 16:00:00 UTC 的毫秒时间戳
        msgtime_utc_evening = 1786464000000
        msg = _make_msg(from_user=_TARGET_USERID, msgtime=msgtime_utc_evening)

        result = fetcher._group_by_date([msg], sender_map=None)

        assert date(2026, 8, 12) in result


class TestFetchDayGenerator:
    """fetch_day — async generator 逐批 yield 行为（每批 SDK 消息立即 yield，不在内存累积）"""

    @staticmethod
    def _make_fetch_fetcher(
        sdk: Optional[MagicMock] = None,
        decryptor: Optional[MagicMock] = None,
        api: Optional[AsyncMock] = None,
        batch_size: int = 500,
    ) -> ChatFetcher:
        """构造 fetch_day 测试用 fetcher：注入 SDK/decryptor/api，禁用限频 sleep，清空群缓存"""
        fetcher = _make_fetcher(api=api)
        fetcher._sdk = sdk if sdk is not None else MagicMock()
        fetcher._decryptor = decryptor if decryptor is not None else MagicMock()
        fetcher._batch_size = batch_size
        fetcher._batch_interval = 0  # 禁用限频 sleep，加速测试
        fetcher._known_roomids = set()
        fetcher._room_name_map = {}
        fetcher._room_detail_cache = {}
        return fetcher

    async def test_single_batch_yields_once(self) -> None:
        """单批 SDK 拉取（< batch_size）解密后 yield 一次，seq 前进为响应 seq"""
        api = AsyncMock()
        api.get_group_detail.return_value = {"name": _ROOM_NAME, "member_list": []}
        sdk = MagicMock()
        sdk.get_chat_data.return_value = {
            "seq": 2,
            "chatdata": [{"seq": 1}, {"seq": 2}],
        }
        decryptor = MagicMock()
        decryptor.decrypt_raw_item.side_effect = [
            _make_msg(from_user=_TARGET_USERID),
            _make_msg(from_user="customer_a"),
        ]
        fetcher = self._make_fetch_fetcher(sdk=sdk, decryptor=decryptor, api=api, batch_size=500)

        seqs: List[int] = []
        async for _batch_msgs, batch_seq in fetcher.fetch_day(last_seq=0):
            seqs.append(batch_seq)

        assert seqs == [2]

    async def test_multi_batch_yields_multiple_times(self) -> None:
        """batch_size=2 时两个 SDK 批次分别 yield，seq 逐批前进"""
        api = AsyncMock()
        api.get_group_detail.return_value = {"name": _ROOM_NAME, "member_list": []}
        sdk = MagicMock()
        sdk.get_chat_data.side_effect = [
            {"seq": 2, "chatdata": [{"seq": 1}, {"seq": 2}]},
            {"seq": 3, "chatdata": [{"seq": 3}]},
        ]
        decryptor = MagicMock()
        decryptor.decrypt_raw_item.side_effect = [
            _make_msg(from_user=_TARGET_USERID),
            _make_msg(from_user="customer_a"),
            _make_msg(from_user="customer_b"),
        ]
        fetcher = self._make_fetch_fetcher(sdk=sdk, decryptor=decryptor, api=api, batch_size=2)

        seqs: List[int] = []
        async for _batch_msgs, batch_seq in fetcher.fetch_day(last_seq=0):
            seqs.append(batch_seq)

        assert seqs == [2, 3]

    async def test_no_new_message_yields_nothing(self) -> None:
        """无新消息（chatdata 为空）不 yield，generator 自然结束"""
        sdk = MagicMock()
        sdk.get_chat_data.return_value = {"seq": 0, "chatdata": []}
        fetcher = self._make_fetch_fetcher(sdk=sdk, batch_size=500)

        seqs: List[int] = []
        async for _batch_msgs, batch_seq in fetcher.fetch_day(last_seq=0):
            seqs.append(batch_seq)

        assert seqs == []

    async def test_room_detail_cache_reused_across_batches(self) -> None:
        """同一 roomid 跨批出现时 get_group_detail 只调一次（缓存跨批复用）"""
        api = AsyncMock()
        api.get_group_detail.return_value = {"name": _ROOM_NAME, "member_list": []}
        sdk = MagicMock()
        sdk.get_chat_data.side_effect = [
            {"seq": 2, "chatdata": [{"seq": 1}, {"seq": 2}]},
            {"seq": 3, "chatdata": [{"seq": 3}]},
        ]
        decryptor = MagicMock()
        decryptor.decrypt_raw_item.side_effect = [
            _make_msg(from_user=_TARGET_USERID, roomid="wr_shared"),
            _make_msg(from_user="customer_a", roomid="wr_shared"),
            _make_msg(from_user="customer_b", roomid="wr_shared"),
        ]
        fetcher = self._make_fetch_fetcher(sdk=sdk, decryptor=decryptor, api=api, batch_size=2)

        async for _batch_msgs, _batch_seq in fetcher.fetch_day(last_seq=0):
            pass

        assert api.get_group_detail.call_count == 1
        api.get_group_detail.assert_called_once_with(chat_id="wr_shared", need_name=1)
