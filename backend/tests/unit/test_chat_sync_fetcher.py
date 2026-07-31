#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_sync_fetcher.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: ChatFetcher._group_by_date 单元测试 — 聚焦 sender_type 发送者类型标记判定

from datetime import date
from typing import Any, Dict, List

from scheduler.chat_sync.fetcher import ChatFetcher

# 测试用目标机器人账号
_TARGET_USERID = "jiedanzhuli6"
# 已知群 roomid（模拟机器人所在的群）
_KNOWN_ROOMID = "wrxxxxxx"
_ROOM_NAME = "测试群"


def _make_fetcher() -> ChatFetcher:
    """
    构造一个绕过 __init__ 的 ChatFetcher 实例，仅设置 _group_by_date 依赖的属性

    :return: 仅含目标方法所需状态的 ChatFetcher 实例
    :rtype: ChatFetcher
    """
    fetcher: ChatFetcher = object.__new__(ChatFetcher)
    fetcher._target_userid = _TARGET_USERID
    fetcher._known_roomids = {_KNOWN_ROOMID}
    fetcher._room_name_map = {_KNOWN_ROOMID: _ROOM_NAME}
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

    def test_unknown_room_message_is_dropped(self) -> None:
        """roomid 不在 _known_roomids 时消息被丢弃，不进入结果"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, roomid="wr_unknown")])

        assert result == {}

    def test_disallowed_msgtype_is_dropped(self) -> None:
        """msgtype 非允许类型（非 text/image）时消息被丢弃"""
        fetcher = _make_fetcher()
        result = fetcher._group_by_date([_make_msg(from_user=_TARGET_USERID, msgtype="emoji")])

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
