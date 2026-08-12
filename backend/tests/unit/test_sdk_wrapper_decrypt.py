#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_sdk_wrapper_decrypt.py
# @Author: 金松
# @Date: 2026/8/12
# @Desc: SDKManager.decrypt_data JSON 解析单元测试
#        验证 C-SDK 明文 JSON 含未转义控制字符（裸 \n/\t）时仍能正确解析，
#        不因 strict 模式抛 JSONDecodeError 而丢弃消息（复现现网丢消息 bug）。
#        macOS 本地 .so 不可加载，mock DecryptData/NewSlice/FreeSlice/GetContentFromSlice
#        四个 C 函数，用真实 json.loads 验证解析行为。

import ctypes
import json
from typing import Any

import pytest

from scheduler.chat_sync.decryptor import MessageDecryptor
from scheduler.chat_sync.sdk_wrapper import SDKManager, Slice_t


def _make_decrypt_manager(content: bytes, ret: int = 0) -> SDKManager:
    """
    构造已注入 mock C 函数的 SDKManager 实例，DecryptData 成功时由
    GetContentFromSlice 返回指定 content 字节，让真实 json.loads 在其上执行。

    :param content: GetContentFromSlice 返回的明文字节（含未转义控制字符）
    :param ret: DecryptData 返回码（0=成功）
    :return: 置为可用且注入 mock 的 SDKManager 实例
    :rtype: SDKManager
    """
    manager = SDKManager(lib_path="dummy", corpid="dummy", secret="dummy")
    manager._available = True
    manager._sdk = object()

    def fake_decrypt_data(encrypt_key: bytes, encrypt_chat_msg: bytes, msg: Any) -> int:
        """
        模拟 DecryptData：忽略密钥/密文，仅按构造参数返回 ret

        :param encrypt_key: 忽略，RSA 解密后的 encrypt_key
        :param encrypt_chat_msg: 忽略，待解密密文
        :param msg: 忽略，输出 Slice
        :return: 构造的返回码
        :rtype: int
        """
        return ret

    def fake_new_slice() -> Any:
        """
        模拟 NewSlice：返回 POINTER(Slice_t)，与真实 C 函数 restype 一致

        :return: POINTER(Slice_t)
        :rtype: Any
        """
        return ctypes.pointer(Slice_t())

    def fake_get_content_from_slice(msg: Any) -> bytes:
        """
        模拟 GetContentFromSlice：返回构造的明文 content

        :param msg: 忽略，Slice 指针
        :return: 构造的明文字节
        :rtype: bytes
        """
        return content

    def fake_free_slice(msg: Any) -> None:
        """
        模拟 FreeSlice：空操作

        :param msg: 忽略，Slice 指针
        :return: None
        :rtype: None
        """
        return None

    manager._DecryptData = fake_decrypt_data
    manager._NewSlice = fake_new_slice
    manager._FreeSlice = fake_free_slice
    manager._GetContentFromSlice = fake_get_content_from_slice
    return manager


class _StubRSA:
    """RSADecryptor 桩：decrypt 原样返回，使 decrypt_raw_item 走到 SDK 解密路径"""

    def decrypt(self, encrypt_random_key_b64: str) -> str:
        """
        桩实现：直接返回占位 encrypt_key

        :param encrypt_random_key_b64: 忽略，待解密的 encrypt_random_key
        :return: 占位 encrypt_key
        :rtype: str
        """
        return "fake-encrypt-key"


class TestDecryptDataJsonControlChar:
    """decrypt_data — C-SDK 明文 JSON 含未转义控制字符的解析"""

    def test_bare_newline_in_content_parsed(self) -> None:
        """明文 text.content 含裸换行 \\n=0x0A 时，decrypt_data 正常解析不抛 JSONDecodeError"""
        # content 内嵌真实换行（0x0A）与制表（0x09），C-SDK 未按 RFC 8259 转义
        content = (
            b'{"msgid":"m1","action":"send","from":"u1","msgtype":"text",'
            b'"roomid":"r1","msgtime":1750000000,'
            b'"text":{"content":"line1\n\tline2"}}'
        )
        manager = _make_decrypt_manager(content)

        result = manager.decrypt_data(encrypt_key="fake-encrypt-key", encrypt_chat_msg="cipher")

        assert result is not None
        assert result["text"]["content"] == "line1\n\tline2"

    def test_bare_control_chars_in_decrypt_raw_item(self) -> None:
        """端到端：decrypt_raw_item 对含裸控制字符的明文不返回 None（不丢消息）"""
        content = (
            '{"msgid":"m2","action":"send","from":"ChenJiaXuan","msgtype":"text",'
            '"roomid":"r1","msgtime":1750000000,'
            '"text":{"content":"多行\n第二行\t缩进"}}'
        ).encode("utf-8")
        manager = _make_decrypt_manager(content)
        decryptor = MessageDecryptor(sdk=manager, rsa_decryptor=_StubRSA())

        raw_item = {
            "seq": 125802,
            "msgid": "m2",
            "encrypt_random_key": "rk",
            "encrypt_chat_msg": "cipher",
        }
        msg = decryptor.decrypt_raw_item(raw_item)

        assert msg is not None
        assert msg["text"]["content"] == "多行\n第二行\t缩进"

    def test_structurally_corrupt_json_still_raises(self) -> None:
        """结构损坏的 JSON（缺闭合括号）仍抛 JSONDecodeError，strict=False 不掩盖真坏数据"""
        content = b'{"msgid":"m3","action":"send"'  # 结构不完整
        manager = _make_decrypt_manager(content)

        with pytest.raises(json.JSONDecodeError):
            manager.decrypt_data(encrypt_key="fake-encrypt-key", encrypt_chat_msg="cipher")
