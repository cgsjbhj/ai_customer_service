#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: sdk_wrapper.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 企微 C-SDK ctypes 封装，提供 Init/GetChatData/DecryptData 调用
#        macOS 环境下 .so 不可加载时优雅降级（日志告警 + 标记不可用）

import ctypes
import json
from typing import Any, Dict, List, Optional, Union

from scheduler.chat_sync._preload import PRELOADED_LIB, PRELOADED_LIB_PATH
from utils.logger_setup import logger

# ── C 结构体定义 ───────────────────────────────────────


class Slice_t(ctypes.Structure):
    """C-SDK Slice_t: 数据切片结构体"""

    _fields_ = [
        ("buf", ctypes.c_char_p),  # 数据缓冲区指针
        ("len", ctypes.c_int),  # 数据长度
    ]


class MediaData_t(ctypes.Structure):
    """C-SDK MediaData_t: 媒体数据分片结构体"""

    _fields_ = [
        ("outindexbuf", ctypes.c_char_p),  # 下次续传 indexbuf
        ("out_len", ctypes.c_int),  # outindexbuf 长度
        ("data", ctypes.c_char_p),  # 本次数据缓冲区
        ("data_len", ctypes.c_int),  # 本次数据长度
        ("is_finish", ctypes.c_int),  # 是否拉取完成(1=完成, 0=未完)
    ]


# WeWorkFinanceSdk_t 是不透明指针，只需指针大小
# NewSdk 返回 WeWorkFinanceSdk_t*，各方法第一个参数都是这个指针
WeWorkFinanceSdk_t = ctypes.c_void_p


class SDKManager:
    """
    企微 C-SDK 管理器
    封装 Init / GetChatData / DecryptData / Destroy 调用
    macOS 或 .so 缺失时标记不可用，不阻塞系统启动
    """

    def __init__(
        self,
        lib_path: str,
        corpid: str,
        secret: str,
        proxy: str = "",
        proxy_pwd: str = "",
        timeout: int = 30,
    ) -> None:
        """
        :param lib_path: .so 库文件路径
        :param corpid: 企业 ID
        :param secret: 会话存档 Secret
        :param proxy: 代理地址 (可选)
        :param proxy_pwd: 代理密码 (可选)
        :param timeout: 超时秒数 (默认 30)
        """
        self.lib_path = lib_path
        self.corpid = corpid
        self.secret = secret
        self.proxy = proxy
        self.proxy_pwd = proxy_pwd
        self.timeout = timeout

        self._lib: Optional[ctypes.CDLL] = None
        self._sdk: Optional[WeWorkFinanceSdk_t] = None
        self._available: bool = False

        # ── 函数引用 ──
        self._NewSdk: Optional[Any] = None
        self._Init: Optional[Any] = None
        self._GetChatData: Optional[Any] = None
        self._DecryptData: Optional[Any] = None
        self._NewSlice: Optional[Any] = None
        self._FreeSlice: Optional[Any] = None
        self._GetContentFromSlice: Optional[Any] = None
        self._GetSliceLen: Optional[Any] = None
        self._DestroySdk: Optional[Any] = None
        self._NewMediaData: Optional[Any] = None
        self._FreeMediaData: Optional[Any] = None
        self._GetMediaData: Optional[Any] = None

    # ── 公开属性 ────────────────────────────────────

    @property
    def is_available(self) -> bool:
        """
        SDK 是否可用
        :return: True 表示 .so 已加载且 Init 成功
        :rtype: bool
        """
        return self._available

    # ── 加载与初始化 ──────────────────────────────────

    def load(self) -> bool:
        """
        加载 .so 库，绑定所有函数签名
        macOS 或 .so 缺失时不抛异常，仅记录 warning 并标记不可用

        :return: 加载成功返回 True，否则 False
        :rtype: bool
        """
        # 使用 _preload 模块预加载的 CDLL — 确保在导入 utils.* 之前已完成
        if PRELOADED_LIB is None:
            logger.warning(f"SDK .so 预加载失败={PRELOADED_LIB_PATH}，SDK 不可用")
            self._available = False
            return False

        self._lib = PRELOADED_LIB
        self._bind_functions()
        logger.info(f"SDK .so 加载成功: {self.lib_path}")
        return True

    def _bind_functions(self) -> None:
        """绑定 C 函数到各函数指针"""
        if self._lib is None:
            return

        self._NewSdk = self._lib.NewSdk  # type: ignore[attr-defined]
        self._Init = self._lib.Init  # type: ignore[attr-defined]
        self._GetChatData = self._lib.GetChatData  # type: ignore[attr-defined]
        self._DecryptData = self._lib.DecryptData  # type: ignore[attr-defined]
        self._NewSlice = self._lib.NewSlice  # type: ignore[attr-defined]
        self._FreeSlice = self._lib.FreeSlice  # type: ignore[attr-defined]
        self._GetContentFromSlice = self._lib.GetContentFromSlice  # type: ignore[attr-defined]
        self._GetSliceLen = self._lib.GetSliceLen  # type: ignore[attr-defined]
        self._DestroySdk = self._lib.DestroySdk  # type: ignore[attr-defined]
        self._NewMediaData = self._lib.NewMediaData  # type: ignore[attr-defined]
        self._FreeMediaData = self._lib.FreeMediaData  # type: ignore[attr-defined]
        self._GetMediaData = self._lib.GetMediaData  # type: ignore[attr-defined]

        # 设置返回类型和参数类型
        self._NewSdk.restype = WeWorkFinanceSdk_t
        self._Init.restype = ctypes.c_int
        self._Init.argtypes = [WeWorkFinanceSdk_t, ctypes.c_char_p, ctypes.c_char_p]
        self._GetChatData.restype = ctypes.c_int
        self._GetChatData.argtypes = [
            WeWorkFinanceSdk_t,
            ctypes.c_ulonglong,
            ctypes.c_ulonglong,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.POINTER(Slice_t),
        ]
        self._DecryptData.restype = ctypes.c_int
        self._DecryptData.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.POINTER(Slice_t),
        ]
        self._NewSlice.restype = ctypes.POINTER(Slice_t)
        self._FreeSlice.argtypes = [ctypes.POINTER(Slice_t)]
        self._GetContentFromSlice.restype = ctypes.c_char_p
        self._GetContentFromSlice.argtypes = [ctypes.POINTER(Slice_t)]
        self._GetSliceLen.restype = ctypes.c_int
        self._GetSliceLen.argtypes = [ctypes.POINTER(Slice_t)]
        self._DestroySdk.restype = None
        self._DestroySdk.argtypes = [WeWorkFinanceSdk_t]
        self._GetMediaData.restype = ctypes.c_int
        self._GetMediaData.argtypes = [
            WeWorkFinanceSdk_t,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.POINTER(MediaData_t),
        ]
        self._NewMediaData.restype = ctypes.POINTER(MediaData_t)
        self._FreeMediaData.argtypes = [ctypes.POINTER(MediaData_t)]

    def init_sdk(self) -> int:
        """
        创建 SDK 实例并调用 Init
        :return: Init 返回码，0 表示成功，非 0 表示错误
        :rtype: int
        """
        if self._NewSdk is None or self._Init is None:
            self._available = False
            return -1

        self._sdk = self._NewSdk()
        ret = self._Init(self._sdk, self.corpid.encode("utf-8"), self.secret.encode("utf-8"))
        self._available = ret == 0
        if not self._available:
            logger.error(f"SDK Init 失败, 错误码: {ret}")
        else:
            logger.info("SDK Init 成功")
        return ret

    # ── 核心方法 ──────────────────────────────────────

    def get_chat_data(self, seq: int, limit: int = 500) -> Union[Dict[str, Any], bool]:
        """
        按 seq 增量拉取会话记录

        :param seq: 起始 seq (第一次传 0, 后续传上次返回的 seq)

        :param limit: 本次最多拉取条数 (<=500)
        :return: GetChatData 返回的 JSON 响应 (含 seq/chatdata[] 等字段)
        :rtype: Dict[str, Any]
        :raises RuntimeError: SDK 未初始化或函数不可用时抛出
        """
        self._require_available()

        if self._GetChatData is None or self._NewSlice is None or self._FreeSlice is None:
            raise RuntimeError("SDK 函数未加载")

        # 申请 C 侧 Slice
        chat_datas = self._NewSlice()

        try:
            proxy_b = self.proxy.encode("utf-8") if self.proxy else None
            proxy_pwd_b = self.proxy_pwd.encode("utf-8") if self.proxy_pwd else None

            ret = self._GetChatData(
                self._sdk,
                ctypes.c_ulonglong(seq),
                ctypes.c_ulonglong(limit),
                proxy_b,
                proxy_pwd_b,
                self.timeout,
                chat_datas,
            )
            logger.info(f"GetChatData 调用完成: seq={seq}, limit={limit}, ret={ret}")
            if ret != 0:
                raise RuntimeError(f"GetChatData 返回错误码: {ret}")

            content = self._GetContentFromSlice(chat_datas)
            logger.info(f"GetChatData 返回内容长度: {len(content)}")
            if content is None:
                return {"seq": seq, "chatdata": []}

            # 信封层防御性一致：与 decrypt_data 同样放宽控制字符（见 decrypt_data 注释）
            data = json.loads(content.decode("utf-8"), strict=False)
            if data.get("errcode") == 301042:
                logger.error(f"IP不在白名单中,msg={data.get('errmsg')}")
                return False
            return data
        except Exception as e:
            logger.exception(f"GetChatData 调用失败: {e}")
            raise e
        finally:
            self._FreeSlice(chat_datas)

    def decrypt_data(self, encrypt_key: str, encrypt_chat_msg: str) -> Dict[str, Any]:
        """
        解密单条加密消息

        :param encrypt_key: RSA 解密后的 encrypt_key (已解密)
        :param encrypt_chat_msg: 从 chatdata 中拿到的 encrypt_chat_msg
        :return: 解密后的消息字典 (含 roomid / msgtype / content / from / msgtime 等)
        :rtype: Dict[str, Any]
        :raises RuntimeError: SDK 未初始化或解密失败时抛出
        """
        self._require_available()

        if self._DecryptData is None or self._NewSlice is None or self._FreeSlice is None:
            raise RuntimeError("SDK 函数未加载")

        msg = self._NewSlice()

        try:
            ret = self._DecryptData(
                encrypt_key.encode("utf-8"),
                encrypt_chat_msg.encode("utf-8"),
                msg,
            )

            if ret != 0:
                raise RuntimeError(f"DecryptData 返回错误码: {ret}")

            content = self._GetContentFromSlice(msg)
            if content is None:
                return {}

            # C-SDK 明文 JSON 未按 RFC 8259 转义字符串内控制字符（裸 \n/\t），
            # strict=False 放行此类字节；结构损坏仍会抛 JSONDecodeError
            return json.loads(content.decode("utf-8"), strict=False)
        finally:
            self._FreeSlice(msg)

    def get_media_data(self, sdkfileid: str) -> Optional[bytes]:
        """
        按 sdkfileid 分片拉取完整媒体文件（图片）

        每次调用拉取约 512KB 分片，依据 outindexbuf 续传，直至 is_finish 标记完成，
        累积各分片 data 字节后拼接返回。

        :param sdkfileid: 图片消息中的 sdkfileid
        :type sdkfileid: str
        :return: 拼接完整的媒体文件字节，文件过大 (10010) 返回 None
        :rtype: Optional[bytes]
        :raises RuntimeError: SDK 未初始化或分片拉取失败时抛出
        """
        self._require_available()

        if self._GetMediaData is None or self._NewMediaData is None or self._FreeMediaData is None:
            raise RuntimeError("SDK 函数未加载")

        chunks: List[bytes] = []
        indexbuf: bytes = b""

        while True:
            media = self._NewMediaData()
            try:
                proxy_b = self.proxy.encode("utf-8") if self.proxy else None
                proxy_pwd_b = self.proxy_pwd.encode("utf-8") if self.proxy_pwd else None

                ret = self._GetMediaData(
                    self._sdk,
                    indexbuf,
                    sdkfileid.encode("utf-8"),
                    proxy_b,
                    proxy_pwd_b,
                    self.timeout,
                    media,
                )
                if ret == 10010:
                    logger.warning(f"GetMediaData 图片过大无法下载, sdkfileid={sdkfileid}")
                    return None
                elif ret == 10009:
                    logger.warning("GetMediaData 不是合法的媒体文件或者已过期, sdkfileid={sdkfileid}")
                    return None
                if ret != 0:
                    raise RuntimeError(f"GetMediaData 返回错误码: {ret}")

                chunks.append(self._read_media_data(media))
                if media.contents.is_finish == 1:
                    break
                indexbuf = media.contents.outindexbuf
            finally:
                self._FreeMediaData(media)

        return b"".join(chunks)

    def _read_media_data(self, media: Any) -> bytes:
        """
        读取 MediaData_t.data 指向的原始字节

        data 字段类型为 c_char_p，直接读取字段值会在首个 NUL 字节处截断
        （二进制图片常含 NUL），因此通过读取字段内存中保存的原始指针，
        再以 data_len 精确读取完整字节。

        :param media: MediaData_t 实例或 POINTER(MediaData_t)
        :type media: Any
        :return: 本次分片的原始数据字节
        :rtype: bytes
        """
        struct = media if isinstance(media, MediaData_t) else media.contents
        data_addr = ctypes.cast(
            ctypes.addressof(struct) + MediaData_t.data.offset,
            ctypes.POINTER(ctypes.c_void_p),
        )[0]
        return ctypes.string_at(data_addr, struct.data_len)

    def destroy(self) -> None:
        """
        销毁 SDK 实例，释放资源
        :return: None
        :rtype: None
        """
        if self._available and self._sdk is not None and self._DestroySdk is not None:
            self._DestroySdk(self._sdk)
            self._sdk = None
            self._available = False
            logger.info("SDK 已销毁")

    # ── 内部辅助 ──────────────────────────────────────

    def _require_available(self) -> None:
        """
        检查 SDK 是否可用，不可用时抛出 RuntimeError

        :raises RuntimeError: SDK 不可用时
        """
        if not self._available or self._sdk is None:
            raise RuntimeError("SDK 不可用，请先调用 load() + init_sdk() 或检查配置")
