#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_record_export.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: 群聊记录 Excel 导出 service 单测 — build_chat_record_xlsx 列序与 Decision 4/5 格式化

import base64
from datetime import date, timedelta
from io import BytesIO
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from openpyxl import load_workbook

from app.services.chat_record_export import (
    _sanitize_excel,
    build_chat_record_xlsx,
    export_chat_records,
)

_HEADERS = (
    "序号",
    "群名称",
    "采集日期",
    "发送人",
    "发送人类型",
    "发送内容",
    "消息时间",
)


def _row(
    roomid: str,
    messages: List[Dict[str, Any]],
    room_name: str = "测试群",
    collect_date: date = date(2026, 8, 5),
) -> Any:
    """
    构造一个群日记录伪对象（SimpleNamespace，仅暴露 service 访问的属性）。

    :param roomid: 企微群聊 ID
    :type roomid: str
    :param messages: 消息数组
    :type messages: List[Dict[str, Any]]
    :param room_name: 群名称
    :type room_name: str
    :param collect_date: 采集日期
    :type collect_date: date
    :return: 群日记录伪对象
    :rtype: Any
    """
    return SimpleNamespace(
        roomid=roomid,
        room_name=room_name,
        collect_date=collect_date,
        messages_json=messages,
    )


def _rows_of(rows: List[Any]) -> List[tuple]:
    """
    渲染 xlsx 并读出全部行（含表头）。

    :param rows: 群日记录列表
    :type rows: List[Any]
    :return: 单元格元组列表
    :rtype: List[tuple]
    """
    decoded = base64.b64decode(base64.b64encode(build_chat_record_xlsx(rows)).decode("ascii"))
    wb = load_workbook(BytesIO(decoded))
    return list(wb.active.iter_rows(values_only=True))


def test_build_chat_record_xlsx_empty_only_header() -> None:
    """
    空数据仅输出表头一行、无数据行。
    :return: None
    :rtype: None
    """
    rows = _rows_of([])
    assert len(rows) == 1
    assert rows[0] == _HEADERS


def test_build_chat_record_xlsx_seq_continuous_across_groups() -> None:
    """
    多群消息平铺后序号跨群连续递增（从 1 起，不按群重置）。
    :return: None
    :rtype: None
    """
    rows = _rows_of(
        [
            _row(
                "wr_a",
                [
                    {
                        "msgid": "a1",
                        "from_user": "u1",
                        "from_user_name": "甲",
                        "msgtype": "text",
                        "content": "x",
                    },
                    {
                        "msgid": "a2",
                        "from_user": "u2",
                        "from_user_name": "乙",
                        "msgtype": "text",
                        "content": "y",
                    },
                ],
            ),
            _row(
                "wr_b",
                [
                    {
                        "msgid": "b1",
                        "from_user": "u3",
                        "from_user_name": "丙",
                        "msgtype": "text",
                        "content": "z",
                    },
                    {
                        "msgid": "b2",
                        "from_user": "u4",
                        "from_user_name": "丁",
                        "msgtype": "text",
                        "content": "w",
                    },
                    {
                        "msgid": "b3",
                        "from_user": "u5",
                        "from_user_name": "戊",
                        "msgtype": "text",
                        "content": "v",
                    },
                ],
            ),
        ]
    )
    assert len(rows) == 6  # 1 表头 + 5 消息
    assert [row[0] for row in rows[1:]] == [1, 2, 3, 4, 5]
    # 群名在各自行上重复
    assert rows[1][1] == "测试群"
    assert rows[4][1] == "测试群"
    # 采集日期列
    assert rows[1][2] == "2026-08-05"


def test_build_chat_record_xlsx_image_url_and_null_placeholder() -> None:
    """
    image 消息填 image_url；image_url 为 null 时填 '-';非 image 消息填 content 原值。
    :return: None
    :rtype: None
    """
    rows = _rows_of(
        [
            _row(
                "wr_img",
                [
                    {
                        "msgid": "img1",
                        "msgtype": "image",
                        "image_url": "https://cos.example.com/x.jpg",
                        "from_user": "u1",
                        "from_user_name": "甲",
                    },
                    {
                        "msgid": "img2",
                        "msgtype": "image",
                        "image_url": None,
                        "from_user": "u1",
                        "from_user_name": "甲",
                    },
                    {
                        "msgid": "img3",
                        "msgtype": "image",
                        "image_url": "",
                        "from_user": "u1",
                        "from_user_name": "甲",
                    },
                    {
                        "msgid": "txt1",
                        "msgtype": "text",
                        "content": "",
                        "from_user": "u2",
                        "from_user_name": "乙",
                    },
                ],
            )
        ]
    )
    assert rows[1][5] == "https://cos.example.com/x.jpg"
    assert rows[2][5] == "-"  # image_url 为 null 填 '-'
    assert rows[3][5] == "-"  # image_url 为空串也填 '-'
    # 非 image 空内容留空串（openpyxl 空单元格读回为 None），不自造占位
    assert rows[4][5] in ("", None)


def test_build_chat_record_xlsx_sender_type_labels() -> None:
    """
    sender_type 1/2/3/其他 分别转 机器人/员工/客户/未知。
    :return: None
    :rtype: None
    """
    messages = [
        {
            "msgid": f"m{i}",
            "msgtype": "text",
            "content": "x",
            "from_user": "u",
            "from_user_name": "名",
            "sender_type": st,
        }
        for i, st in enumerate([1, 2, 3, 0, None, "2"])
    ]
    rows = _rows_of([_row("wr_st", messages)])
    labels = [row[4] for row in rows[1:]]
    assert labels == ["机器人", "员工", "客户", "未知", "未知", "员工"]


def test_build_chat_record_xlsx_sender_name_fallback() -> None:
    """
    发送人名称为空时回退发送人 ID；两者皆空填 '-';群名称空回退 roomid。
    :return: None
    :rtype: None
    """
    rows = _rows_of(
        [
            SimpleNamespace(
                roomid="wr_fallback",
                room_name=None,
                collect_date=date(2026, 8, 5),
                messages_json=[
                    {
                        "msgid": "m1",
                        "from_user": "staff123",
                        "from_user_name": None,
                        "msgtype": "text",
                        "content": "x",
                    },
                    {
                        "msgid": "m2",
                        "from_user": "",
                        "from_user_name": "",
                        "msgtype": "text",
                        "content": "y",
                    },
                ],
            )
        ]
    )
    assert rows[1][3] == "staff123"  # 名称缺失回退 ID
    assert rows[2][3] == "-"  # 名称与 ID 皆空
    assert rows[1][1] == "wr_fallback"  # 群名称空回退 roomid


def test_build_chat_record_xlsx_msgtime_format() -> None:
    """
    消息时间毫秒时间戳转东八区 YYYY-MM-DD HH:MM:SS。
    :return: None
    :rtype: None
    """
    rows = _rows_of(
        [
            _row(
                "wr_t",
                [
                    {
                        "msgid": "m1",
                        "from_user": "u",
                        "msgtype": "text",
                        "content": "x",
                        "msgtime": 1722873600000,
                    },
                    {
                        "msgid": "m2",
                        "from_user": "u",
                        "msgtype": "text",
                        "content": "y",
                        "msgtime": None,
                    },
                ],
            )
        ]
    )
    assert rows[1][6] == "2024-08-06 00:00:00"  # 1722873600000 ms = 2024-08-06 00:00:00 CST
    assert rows[2][6] in ("", None)  # 空 msgtime 留空串（openpyxl 空单元格读回为 None）


def test_build_chat_record_xlsx_strips_illegal_xml_control_chars() -> None:
    """
    消息内容/发送人名含非法 XML 控制字符（垂直制表符 \\x0b、换页符 \\x0c、NUL \\x00 等）时被剔除，
    导出不抛 IllegalCharacterError；合法控制字符 \\t \\n 保留。
    :return: None
    :rtype: None
    """
    rows = _rows_of(
        [
            _row(
                "wr_ctrl",
                [
                    {
                        "msgid": "m1",
                        "from_user": "u",
                        "from_user_name": "甲\x0b乙",
                        "msgtype": "text",
                        "content": "摘要：\x0b1、\t制表\n换行\x0c\x1f",
                    },
                ],
            )
        ]
    )
    # \x0b 被剔除后发送人名只剩「甲乙」
    assert rows[1][3] == "甲乙"
    # \x0b \x0c \x1f 被剔除；\t \n 保留（\r 见 _sanitize_excel 单测，xlsx 往返会规范化 \r 为 \n）
    assert rows[1][5] == "摘要：1、\t制表\n换行"


def test_sanitize_excel_keeps_legal_control_chars() -> None:
    """
    _sanitize_excel 剔除全部非法控制字符、保留 \\t \\n \\r。
    :return: None
    :rtype: None
    """
    # 含 \t \n \r 与全部非法控制字符（0x00-0x08 / 0x0b / 0x0c / 0x0e-0x1f）
    illegal = "".join(chr(c) for c in range(0x20) if c not in (0x09, 0x0A, 0x0D))
    assert _sanitize_excel("a\tb\nc\rd" + illegal) == "a\tb\nc\rd"


async def test_export_chat_records_defaults_to_yesterday(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    collect_date 空串时默认前一天，文件名与查询日期一致。
    :param monkeypatch: pytest 的 monkeypatch 夹具
    :type monkeypatch: pytest.MonkeyPatch
    :return: None
    :rtype: None
    """
    db = SimpleNamespace()
    expected_date = (date.today() - timedelta(days=1)).isoformat()

    class _FakeRepo:
        def __init__(self, _db: Any) -> None:
            self._db = _db

        async def list_all_by_date(self, collect_date: str) -> List[Any]:
            assert collect_date == expected_date
            return [
                _row(
                    "wr_a",
                    [
                        {
                            "msgid": "m1",
                            "msgtype": "text",
                            "content": "x",
                            "from_user": "u",
                        }
                    ],
                )
            ]

    import app.services.chat_record_export as m

    monkeypatch.setattr(m, "ChatRecordRepository", _FakeRepo)

    filename, content_base64 = await export_chat_records(db, "")
    assert filename == f"chat_records_{expected_date}.xlsx"
    decoded = base64.b64decode(content_base64)
    wb = load_workbook(BytesIO(decoded))
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0] == _HEADERS
    assert len(rows) == 2
