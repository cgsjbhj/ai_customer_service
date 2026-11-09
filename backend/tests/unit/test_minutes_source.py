#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_minutes_source.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 纪要群聊来源适配器单测（spec: report-minutes「纪要来源与识别口径」）

from typing import Any, Dict, List, Tuple

from app.services.minutes_source import (
    MINUTES_SOURCE_WECOM_GROUP,
    collect_wecom_group_minutes,
)

_GROUPS: List[Tuple[str, str, List[Dict[str, Any]]]] = [
    (
        "wr_1",
        "观麦实施服务群",
        [
            {
                "msgid": "m1",
                "sender_type": 3,
                "from_user": "ext_cust",
                "from_user_name": "客户",
                "msgtime": 100,
                "content": "【##实施纪要##】一、基本信息\n客户名：A",
            },
            {
                "msgid": "m2",
                "sender_type": 2,
                "from_user": "wx_member",
                "from_user_name": "孟然",
                "msgtime": 200,
                "content": "【##实施纪要##】一、基本信息\n客户名：太原嘉多悦",
            },
            {
                "msgid": "m3",
                "sender_type": 2,
                "from_user": "wx_member",
                "from_user_name": "孟然",
                "msgtime": 300,
                "content": "【##回访纪要##】一、基本信息\n客户名：海南鸿骏",
            },
            {
                "msgid": "m4",
                "sender_type": 2,
                "from_user": "wx_outsider",
                "from_user_name": "路人员工",
                "msgtime": 400,
                "content": "【##实施纪要##】一、基本信息\n客户名：B",
            },
            # 引用他人纪要（标记不在行首）不识别
            {
                "msgid": "m5",
                "sender_type": 2,
                "from_user": "wx_member",
                "from_user_name": "孟然",
                "msgtime": 500,
                "content": "转发：【##实施纪要##】一、基本信息\n客户名：C",
            },
        ],
    ),
    (
        "wr_2",
        "另一个群",
        [
            # 同人同类型同正文重复提交 → 合并计 1 条并标注
            {
                "msgid": "m6",
                "sender_type": 2,
                "from_user": "wx_member",
                "from_user_name": "孟然",
                "msgtime": 600,
                "content": "【##实施纪要##】一、基本信息\n客户名：太原嘉多悦",
            },
        ],
    ),
]


def test_collect_filters_and_metadata() -> None:
    """成员限定、类型识别、来源元数据；非成员与标记不在行首的消息被忽略。"""
    entries = collect_wecom_group_minutes(_GROUPS, {"wx_member"})

    assert [(e.msgid, e.minutes_type) for e in entries] == [("m2", "implementation"), ("m3", "visit")]
    first = entries[0]
    assert first.sender_wx == "wx_member" and first.sender_name == "孟然"
    assert first.roomid == "wr_1" and first.room_name == "观麦实施服务群"
    assert first.source == MINUTES_SOURCE_WECOM_GROUP
    assert first.body.startswith("一、基本信息")


def test_dedup_same_day_same_content() -> None:
    """同人同类型同正文：合并计 1 条并标 dedup（保留最早一条）。"""
    entries = collect_wecom_group_minutes(_GROUPS, {"wx_member"})
    impl = [e for e in entries if e.minutes_type == "implementation"]
    assert len(impl) == 1
    assert impl[0].msgid == "m2"
    assert impl[0].dedup is True


def test_empty_member_set_returns_empty() -> None:
    """未配置任何实施组成员：不产生条目。"""
    assert collect_wecom_group_minutes(_GROUPS, set()) == []


def test_marker_without_brackets_full_chain() -> None:
    """无括号/空格变体标记经来源适配器全链路命中（spec: #/## 各侧自选、【】可省略）。"""
    groups: List[Tuple[str, str, List[Dict[str, Any]]]] = [
        (
            "wr_3",
            "观麦实施服务群3",
            [
                {
                    "msgid": "nb1",
                    "sender_type": 2,
                    "from_user": "wx_member",
                    "from_user_name": "汪洋",
                    "msgtime": 700,
                    "content": "##回访纪要##\n一、基本信息\n1、客户名：成都吉蓉老兵餐饮",
                },
                {
                    "msgid": "nb2",
                    "sender_type": 2,
                    "from_user": "wx_member",
                    "from_user_name": "张嘟",
                    "msgtime": 800,
                    "content": "【##实施纪要# #】\n基本信息\n客户名：高新区富德食品",
                },
            ],
        )
    ]
    entries = collect_wecom_group_minutes(groups, {"wx_member"})
    assert [(e.msgid, e.minutes_type) for e in entries] == [("nb1", "visit"), ("nb2", "implementation")]
    assert entries[0].body.startswith("一、基本信息")
    assert entries[1].body.startswith("基本信息")


def test_same_content_different_days_kept_both() -> None:
    """跨日窗口（月报）：同人同正文但不同日不合并，各计 1 条。"""
    day_ms = 1_781_184_000_000  # 2026-06-12 00:00 CST（任一整点基准）
    groups: List[Tuple[str, str, List[Dict[str, Any]]]] = [
        (
            "wr_1",
            "群",
            [
                {
                    "msgid": "d1",
                    "sender_type": 2,
                    "from_user": "wx_member",
                    "from_user_name": "孟然",
                    "msgtime": day_ms,
                    "content": "【##实施纪要##】一、基本信息\n客户名：X",
                },
                {
                    "msgid": "d2",
                    "sender_type": 2,
                    "from_user": "wx_member",
                    "from_user_name": "孟然",
                    "msgtime": day_ms + 86_400_000,  # 次日
                    "content": "【##实施纪要##】一、基本信息\n客户名：X",
                },
            ],
        )
    ]
    entries = collect_wecom_group_minutes(groups, {"wx_member"})
    assert [e.msgid for e in entries] == ["d1", "d2"]
    assert all(e.dedup is False for e in entries)
