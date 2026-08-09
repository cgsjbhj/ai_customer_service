#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_sdk_wrapper_media.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: SDKManager.get_media_data 分片拉取单元测试
#        macOS 本地 .so 不可加载，mock NewMediaData/GetMediaData/FreeMediaData 三个
#        C 函数，用真实 ctypes MediaData_t 实例验证分片累积 / 续传 / 释放 / 错误路径。

import ctypes
from typing import Any, List

import pytest

from scheduler.chat_sync.sdk_wrapper import MediaData_t, SDKManager


class _FakeMediaSdk:
    """
    模拟 C-SDK 媒体分片拉取（NewMediaData / GetMediaData / FreeMediaData 行为）

    构造时传入各分片二进制数据与对应续传 indexbuf，最后一个分片视为收尾分片
    （is_finish=1），内部按调用顺序依次返回分片字段。

    :param chunks: 各分片的二进制数据（最后一个为收尾分片）
    :param indexbufs: 各非收尾分片对应的下次续传 indexbuf
    """

    def __init__(self, chunks: List[bytes], indexbufs: List[bytes]) -> None:
        """
        :param chunks: 各分片的二进制数据（最后一个为收尾分片）
        :param indexbufs: 各非收尾分片对应的下次续传 indexbuf
        """
        self._chunks = chunks
        self._indexbufs = indexbufs
        self._buffers: List[Any] = []
        self.call_count = 0
        self.freed_count = 0
        self.seen_indexbufs: List[bytes] = []

    def new_media_data(self) -> Any:
        """
        模拟 NewMediaData：返回 POINTER(MediaData_t)，与真实 C 函数 restype 一致

        :return: POINTER(MediaData_t)
        :rtype: Any
        """
        return ctypes.pointer(MediaData_t())

    def get_media_data(
        self,
        sdk: Any,
        indexbuf: bytes,
        sdkfileid: bytes,
        proxy: Any,
        passwd: Any,
        timeout: int,
        media: MediaData_t,
    ) -> int:
        """
        模拟 GetMediaData：按调用顺序写入本次分片字段，始终返回 0

        :param sdk: 忽略，SDK 指针
        :param indexbuf: 本次传入的续传 indexbuf
        :param sdkfileid: 忽略，sdkfileid
        :param proxy: 忽略，代理地址
        :param passwd: 忽略，代理密码
        :param timeout: 忽略，超时秒数
        :param media: 待填充的 MediaData_t 实例
        :return: 始终返回 0 表示成功
        :rtype: int
        """
        self.seen_indexbufs.append(indexbuf)
        i = self.call_count
        self.call_count += 1
        data = self._chunks[i]
        is_finish = 1 if i == len(self._chunks) - 1 else 0
        next_index = b"" if is_finish else self._indexbufs[i]

        # create_string_buffer 以精确长度创建含 NUL 的二进制缓冲区
        buf = ctypes.create_string_buffer(data, len(data))
        self._buffers.append(buf)  # 保持 buffer 存活，避免悬垂指针
        media.contents.data = ctypes.cast(buf, ctypes.c_char_p)
        media.contents.data_len = len(data)
        media.contents.outindexbuf = next_index
        media.contents.out_len = len(next_index)
        media.contents.is_finish = is_finish
        return 0

    def free_media_data(self, media: MediaData_t) -> None:
        """
        模拟 FreeMediaData：释放分片内存

        :param media: 忽略，分片实例
        :return: None
        :rtype: None
        """
        self.freed_count += 1


def _make_manager(fake: _FakeMediaSdk, proxy: str = "", proxy_pwd: str = "", timeout: int = 30) -> SDKManager:
    """
    构造已注入 mock C 函数的 SDKManager 实例

    :param fake: mock C 函数容器
    :param proxy: 代理地址
    :param proxy_pwd: 代理密码
    :param timeout: 超时秒数
    :return: 置为可用且注入 mock 的 SDKManager 实例
    :rtype: SDKManager
    """
    manager = SDKManager(
        lib_path="dummy",
        corpid="dummy",
        secret="dummy",
        proxy=proxy,
        proxy_pwd=proxy_pwd,
        timeout=timeout,
    )
    manager._available = True
    manager._sdk = object()
    manager._NewMediaData = fake.new_media_data
    manager._GetMediaData = fake.get_media_data
    manager._FreeMediaData = fake.free_media_data
    return manager


class TestGetMediaData:
    """get_media_data — 分片累积与循环控制"""

    def test_multi_chunk_accumulation(self) -> None:
        """多分片（3 片）累积成完整 bytes，且每次分片均被 FreeMediaData 释放"""
        chunks = [b"\x00\x01\x02" + b"A" * 300, b"B" * 512, b"C" * 128]
        indexbufs = [b"idx-1", b"idx-2"]
        fake = _FakeMediaSdk(chunks, indexbufs)
        manager = _make_manager(fake)

        result = manager.get_media_data("sdkfileid-1")

        assert result == b"".join(chunks)
        assert fake.call_count == 3
        assert fake.freed_count == 3

    def test_single_chunk_is_finish_stops_loop(self) -> None:
        """单分片 is_finish=1 时循环只调用一次即结束"""
        fake = _FakeMediaSdk([b"single-chunk"], [])
        manager = _make_manager(fake)

        result = manager.get_media_data("sdkfileid-1")

        assert result == b"single-chunk"
        assert fake.call_count == 1
        assert fake.freed_count == 1

    def test_outindexbuf_continuation_passed_to_next_call(self) -> None:
        """首次传空 indexbuf，后续每次传上次返回的 outindexbuf"""
        chunks = [b"first", b"second", b"third"]
        indexbufs = [b"continue-1", b"continue-2"]
        fake = _FakeMediaSdk(chunks, indexbufs)
        manager = _make_manager(fake)

        result = manager.get_media_data("sdkfileid-1")

        assert result == b"firstsecondthird"
        assert fake.seen_indexbufs == [b"", b"continue-1", b"continue-2"]

    def test_ret_nonzero_raises_runtime_error_and_frees(self) -> None:
        """GetMediaData 返回非 0 时抛 RuntimeError，且 finally 仍释放该分片"""
        fake = _FakeMediaSdk([b"x"], [])

        def failing_get(
            sdk: Any,
            indexbuf: bytes,
            sdkfileid: bytes,
            proxy: Any,
            passwd: Any,
            timeout: int,
            media: MediaData_t,
        ) -> int:
            """
            模拟 GetMediaData 失败返回码 1001

            :param sdk: 忽略
            :param indexbuf: 忽略
            :param sdkfileid: 忽略
            :param proxy: 忽略
            :param passwd: 忽略
            :param timeout: 忽略
            :param media: 忽略
            :return: 非 0 错误码
            :rtype: int
            """
            return 1001

        fake.get_media_data = failing_get
        manager = _make_manager(fake)

        with pytest.raises(RuntimeError, match="1001"):
            manager.get_media_data("sdkfileid-1")

        assert fake.freed_count == 1

    def test_ret_10010_returns_none_and_frees(self) -> None:
        """GetMediaData 返回 10010 (数据过长) 时返回 None，不抛异常，且 finally 仍释放"""
        fake = _FakeMediaSdk([b"x"], [])

        def too_large_get(
            sdk: Any,
            indexbuf: bytes,
            sdkfileid: bytes,
            proxy: Any,
            passwd: Any,
            timeout: int,
            media: MediaData_t,
        ) -> int:
            return 10010

        fake.get_media_data = too_large_get
        manager = _make_manager(fake)

        result = manager.get_media_data("sdkfileid-1")

        assert result is None
        assert fake.freed_count == 1

    def test_data_containing_nul_not_truncated(self) -> None:
        """data 中含 NUL 字节时按 data_len 完整读取，不被 c_char_p .value 截断"""
        nul_chunk = b"\xff\x00\x00binary\x00\x00\x00\xfe"
        fake = _FakeMediaSdk([nul_chunk], [])
        manager = _make_manager(fake)

        result = manager.get_media_data("sdkfileid-1")

        assert result == nul_chunk

    def test_proxy_and_timeout_passed_to_get_media_data(self) -> None:
        """self.proxy / self.proxy_pwd / self.timeout 透传给 GetMediaData"""
        captured: dict = {}

        def capturing_get(
            sdk: Any,
            indexbuf: bytes,
            sdkfileid: bytes,
            proxy: Any,
            passwd: Any,
            timeout: int,
            media: MediaData_t,
        ) -> int:
            """
            模拟 GetMediaData 并记录 proxy/passwd/timeout/sdkfileid

            :param sdk: 忽略
            :param indexbuf: 忽略
            :param sdkfileid: 记录 sdkfileid
            :param proxy: 记录代理地址
            :param passwd: 记录代理密码
            :param timeout: 记录超时秒数
            :param media: 填充为收尾分片
            :return: 0
            :rtype: int
            """
            captured["sdkfileid"] = sdkfileid
            captured["proxy"] = proxy
            captured["passwd"] = passwd
            captured["timeout"] = timeout
            buf = ctypes.create_string_buffer(b"data", 4)
            fake._buffers.append(buf)  # 保持 buffer 存活，避免悬垂指针
            media.contents.data = ctypes.cast(buf, ctypes.c_char_p)
            media.contents.data_len = 4
            media.contents.outindexbuf = b""
            media.contents.is_finish = 1
            return 0

        fake = _FakeMediaSdk([b"data"], [])
        fake.get_media_data = capturing_get
        manager = _make_manager(fake, proxy="socks5://proxy", proxy_pwd="user:pwd", timeout=15)

        manager.get_media_data("sdkfileid-9")

        assert captured["sdkfileid"] == b"sdkfileid-9"
        assert captured["proxy"] == b"socks5://proxy"
        assert captured["passwd"] == b"user:pwd"
        assert captured["timeout"] == 15


class TestGetMediaDataGuard:
    """get_media_data — 前置守卫"""

    def test_not_available_raises_runtime_error(self) -> None:
        """SDK 不可用（_available=False）时抛 RuntimeError，复用降级路径"""
        manager = SDKManager(lib_path="dummy", corpid="dummy", secret="dummy")
        manager._available = False

        with pytest.raises(RuntimeError, match="SDK 不可用"):
            manager.get_media_data("sdkfileid-1")

    def test_functions_not_loaded_raises_runtime_error(self) -> None:
        """C 函数指针未绑定（None）时抛 RuntimeError"""
        manager = SDKManager(lib_path="dummy", corpid="dummy", secret="dummy")
        manager._available = True
        manager._sdk = object()

        with pytest.raises(RuntimeError, match="函数未加载"):
            manager.get_media_data("sdkfileid-1")
