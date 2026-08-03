#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_decryptor_format.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: MessageDecryptor 解密格式化层单元测试
#        验证 _format / extract_image_meta 对 image 消息提取 md5sum/filesize，
#        text 消息输出不受影响（纯 dict 构造，不依赖 SDK/DB）

from typing import Any, Dict

from scheduler.chat_sync.decryptor import MessageDecryptor


def _image_msg() -> Dict[str, Any]:
    """构造企微 image 消息明文体（decrypt_data 返回结构）"""
    return {
        "msgid": "m1",
        "msgtype": "image",
        "image": {"sdkfileid": "fid", "md5sum": "abc123", "filesize": 1024},
        "roomid": "r1",
        "msgtime": 1750000000,
        "from": "u1",
    }


def _text_msg() -> Dict[str, Any]:
    """构造企微 text 消息明文体（decrypt_data 返回结构）"""
    return {
        "msgid": "m2",
        "msgtype": "text",
        "text": {"content": "hi"},
        "roomid": "r1",
        "msgtime": 1750000000,
        "from": "u2",
    }


class TestExtractImageMeta:
    """extract_image_meta 提取 md5sum/filesize"""

    def test_image_returns_md5_and_filesize(self):
        """image 消息返回 md5sum/filesize 实际值"""
        meta: Dict[str, Any] = MessageDecryptor.extract_image_meta(_image_msg())
        assert meta == {"md5sum": "abc123", "filesize": 1024}

    def test_text_returns_none(self):
        """text 消息两键均为 None"""
        meta: Dict[str, Any] = MessageDecryptor.extract_image_meta(_text_msg())
        assert meta == {"md5sum": None, "filesize": None}

    def test_image_missing_meta_returns_none(self):
        """image 消息缺 md5sum/filesize 字段时返回 None"""
        msg: Dict[str, Any] = {
            "msgid": "m3",
            "msgtype": "image",
            "image": {"sdkfileid": "fid"},
            "roomid": "r1",
            "msgtime": 1750000000,
            "from": "u1",
        }
        meta: Dict[str, Any] = MessageDecryptor.extract_image_meta(msg)
        assert meta == {"md5sum": None, "filesize": None}


class TestFormat:
    """_format 统一输出结构"""

    def test_image_contains_md5_and_filesize(self):
        """image 消息格式化输出含 md5sum/filesize 正确值，其余字段不受影响"""
        formatted: Dict[str, Any] = MessageDecryptor._format(_image_msg())
        assert formatted is not None
        assert formatted["md5sum"] == "abc123"
        assert formatted["filesize"] == 1024
        assert formatted["sdkfileid"] == "fid"
        assert formatted["content"] == "【图片】"
        assert formatted["msgid"] == "m1"
        assert formatted["from_user"] == "u1"
        assert formatted["msgtype"] == "image"
        assert formatted["msgtime"] == 1750000000
        assert formatted["roomid"] == "r1"

    def test_text_md5_and_filesize_are_none(self):
        """text 消息 md5sum/filesize 为 None，且其余字段不受影响"""
        formatted: Dict[str, Any] = MessageDecryptor._format(_text_msg())
        assert formatted is not None
        assert formatted["md5sum"] is None
        assert formatted["filesize"] is None
        assert formatted["sdkfileid"] is None
        assert formatted["content"] == "hi"
        assert formatted["msgid"] == "m2"
        assert formatted["from_user"] == "u2"
        assert formatted["msgtype"] == "text"
        assert formatted["msgtime"] == 1750000000
        assert formatted["roomid"] == "r1"

    def test_missing_required_fields_returns_none(self):
        """缺少 msgid/roomid/msgtime 任一字段时返回 None"""
        assert MessageDecryptor._format({"msgtype": "image"}) is None
