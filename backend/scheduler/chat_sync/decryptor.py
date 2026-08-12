#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: decryptor.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: C-SDK 解密层
#        从 SDKManager.GetChatData 返回的原始数据中提取密文，
#        调用 SDKManager.DecryptData 解密为明文 JSON，
#        再按 msgtype/roomid 过滤筛选

import json
from typing import Any, Dict, List, Optional

from scheduler.chat_sync.crypto import RSADecryptor
from scheduler.chat_sync.sdk_wrapper import SDKManager
from utils.logger_setup import logger


class MessageDecryptor:
    """
    消息解密器

    职责：
    1. 将 SDKManager 拉取的原始数据逐一调 DecryptData 解密
    2. 明文 JSON 解析 + 基础验证
    3. maiyun 所在群的过滤（由上层 fetcher 注入已知群集合）
    """

    # 支持的全部消息类型
    ALLOWED_MSGTYPES = {"text", "image", "voice", "video", "file", "link", "weapp"}

    def __init__(self, sdk: SDKManager, rsa_decryptor: RSADecryptor) -> None:
        """
        :param sdk: 已初始化的 SDKManager 实例
        :param rsa_decryptor: RSA 解密器（用于解密 encrypt_random_key）
        """
        self._sdk = sdk
        self._rsa = rsa_decryptor

    # ── 解密单条 ───────────────────────────────────────

    def decrypt_raw_item(self, raw_item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        对单条 raw_item 进行解密

        :param raw_item: C-SDK 原始消息项 (含 seq, msgid, encrypt_random_key 等)
        :return: 解密后的明文消息体 (bytes 字段已 decode 为 str)；失败返回 None
        :rtype: Optional[Dict[str, Any]]
        """
        encrypt_random_key: str = raw_item.get("encrypt_random_key", "")
        encrypt_chat_msg: str = raw_item.get("encrypt_chat_msg", "")

        if not encrypt_random_key or not encrypt_chat_msg:
            logger.debug(f"跳过空数据: seq={raw_item.get('seq')}")
            return None

        try:
            # 先 RSA 解密 encrypt_random_key → encrypt_key
            encrypt_key = self._rsa.decrypt(encrypt_random_key)
        except ValueError as exc:
            logger.warning(f"RSA 解密失败 ({exc})，跳过: msgid={raw_item.get('msgid')}")
            return None
        except RuntimeError as exc:
            logger.error(f"RSA 解密器未初始化 ({exc})，跳过: msgid={raw_item.get('msgid')}")
            return None

        try:
            decrypted = self._sdk.decrypt_data(
                encrypt_key=encrypt_key,
                encrypt_chat_msg=encrypt_chat_msg,
            )
        except Exception:
            logger.exception(f"DecryptData 失败: msgid={raw_item.get('msgid')}")
            return None

        if not decrypted:
            logger.warning(f"DecryptData 返回空: msgid={raw_item.get('msgid')}")
            return None

        # decrypt_data 已返回解析好的 dict，直接使用
        msg = decrypted
        return msg

    # ── 过滤 ───────────────────────────────────────────

    def is_allowed_msgtype(self, msg: Dict[str, Any]) -> bool:
        """
        判断消息类型是否在允许列表中

        :param msg: 解密后的消息字典
        :return: True 表示该消息类型允许保留
        :rtype: bool
        """
        msgtype: str = msg.get("msgtype", "")
        return msgtype in self.ALLOWED_MSGTYPES

    def has_roomid(self, msg: Dict[str, Any]) -> bool:
        """
        判断是否为群聊消息（roomid 非空）

        :param msg: 解密后的消息字典
        :return: True 表示群聊消息
        :rtype: bool
        """
        roomid: str = msg.get("roomid", "")
        return bool(roomid)

    def is_in_known_rooms(self, msg: Dict[str, Any], known_roomids: set) -> bool:
        """
        判断消息是否来自已知的目标群

        :param msg: 解密后的消息字典
        :param known_roomids: maiyun 所在的群 roomid 集合
        :return: True 表示消息来自目标群
        :rtype: bool
        """
        roomid: str = msg.get("roomid", "")
        return roomid in known_roomids

    # ── 提取非文本字段 ─────────────────────────────────

    # 非文本消息类型的占位文本
    _CONTENT_PLACEHOLDER: Dict[str, str] = {
        "image": "【图片】",
        "voice": "【语音】",
        "video": "【视频】",
        "file": "【文件】",
        "link": "【链接】",
        "weapp": "【小程序】",
    }

    @staticmethod
    def extract_content(msg: Dict[str, Any]) -> Optional[str]:
        """
        从消息中提取文本内容或媒体类型占位文本。
        未知消息类型将其 msgtype 子对象序列化为 JSON 字符串，保留原始内容。

        :param msg: 解密后的消息字典
        :return: 文本内容；非文本类型返回对应占位文本；未知类型返回 JSON 字符串；无数据返回 None
        :rtype: Optional[str]
        """
        msgtype: str = msg.get("msgtype", "")
        msg_data = msg.get(msgtype, {})

        if msgtype == "text":
            return msg_data.get("content")

        placeholder = MessageDecryptor._CONTENT_PLACEHOLDER.get(msgtype)
        if placeholder is not None:
            return placeholder

        # 未知消息类型：将子对象序列化为 JSON 保留原始内容
        if msg_data and isinstance(msg_data, dict):
            try:
                return json.dumps(msg_data, ensure_ascii=False)
            except (TypeError, ValueError):
                return str(msg_data)
        return None

    @staticmethod
    def extract_sdkfileid(msg: Dict[str, Any]) -> Optional[str]:
        """
        提取 sdkfileid（图片/语音/视频/文件消息）。

        :param msg: 解密后的消息字典
        :return: sdkfileid 字符串，不含则返回 None
        :rtype: Optional[str]
        """
        msgtype: str = msg.get("msgtype", "")
        msg_data = msg.get(msgtype, {})

        if msgtype in ("image", "voice", "video", "file"):
            return msg_data.get("sdkfileid")

        return None

    @staticmethod
    def extract_image_meta(msg: Dict[str, Any]) -> Dict[str, Any]:
        """
        提取图片消息的 md5sum / filesize 元数据

        :param msg: 解密后的消息字典
        :return: 图片元数据字典；非 image 消息两键均为 None
        :rtype: Dict[str, Any]
        """
        msgtype: str = msg.get("msgtype", "")
        msg_data = msg.get("image", {})

        if msgtype == "image":
            return {
                "md5sum": msg_data.get("md5sum"),
                "filesize": msg_data.get("filesize"),
            }

        return {"md5sum": None, "filesize": None}

    # ── 批量处理 ───────────────────────────────────────

    def process_raw_items(
        self,
        raw_items: List[Dict[str, Any]],
        known_roomids: set,
    ) -> List[Dict[str, Any]]:
        """
        批量解密 + 过滤

        处理流程：
        1. 解密每条 raw_item
        2. 过滤非群聊消息
        3. 过滤不在 known_roomids 中的群
        4. 按 ALLOWED_MSGTYPES 过滤不支持的消息类型
        5. 格式化为统一结构

        :param raw_items: C-SDK 原始消息列表
        :param known_roomids: maiyun 所在的群 roomid 集合
        :return: 格式化后的消息列表 (已通过全部过滤)
        :rtype: List[Dict[str, Any]]
        """
        result: List[Dict[str, Any]] = []

        for item in raw_items:
            msg = self.decrypt_raw_item(item)
            if msg is None:
                continue

            if not self.has_roomid(msg):
                continue

            if not self.is_in_known_rooms(msg, known_roomids):
                continue

            if not self.is_allowed_msgtype(msg):
                continue

            formatted = self._format(msg)
            if formatted:
                result.append(formatted)

        return result

    @staticmethod
    def _format(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        将解密消息格式化为统一结构

        :param msg: 解密后的消息字典
        :return: 格式化字典；缺少必要字段返回 None
        :rtype: Optional[Dict[str, Any]]
        """
        msgid = msg.get("msgid")
        msgtime = msg.get("msgtime")
        roomid = msg.get("roomid")
        msgtype = msg.get("msgtype")

        if not msgid or not roomid or not msgtime:
            logger.debug(f"消息缺少必要字段: msgid={msgid}, roomid={roomid}")
            return None

        image_meta: Dict[str, Any] = MessageDecryptor.extract_image_meta(msg)

        return {
            "msgid": msgid,
            "from_user": msg.get("from", ""),
            "msgtype": msgtype,
            "content": MessageDecryptor.extract_content(msg),
            "sdkfileid": MessageDecryptor.extract_sdkfileid(msg),
            "md5sum": image_meta["md5sum"],
            "filesize": image_meta["filesize"],
            "msgtime": msgtime,
            "roomid": roomid,
        }
