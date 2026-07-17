#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: ws.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: 对话 WebSocket 的 msgpack 协议层 - 消息类型常量、统一响应信封构造与编解码

from typing import Any, Dict, Optional

import msgpack

# 协议版本 (统一信封顶层 v 字段, 当前 = 1, 未来升级按 v 分流)
WS_PROTOCOL_VERSION: int = 1

# ── 客户端 → 服务端 消息类型 ────────────────────────────────────
MSG_TYPE_AUTH: str = "auth"  # 鉴权 (携带 token, 可选 session_id 续聊历史会话)
MSG_TYPE_MESSAGE: str = "message"  # 发送对话消息 (携带 content / msg_id)
MSG_TYPE_PING: str = "ping"  # 应用层心跳保活

# ── 服务端 → 客户端 消息类型 (统一信封 {type, code, msg, data, v}) ──
MSG_TYPE_REPLY: str = "reply"  # 对话消息回复 (成功含 question/answer, 失败含 msg_id)
MSG_TYPE_PONG: str = "pong"  # 心跳响应


def pack_msg(msg: Dict[str, Any]) -> bytes:
    """
    将消息字典编码为 msgpack 二进制字节串 (供 WebSocket send_bytes 发送)

    :param msg: 消息字典
    :type msg: Dict[str, Any]
    :return: msgpack 编码后的字节串
    :rtype: bytes
    """
    return msgpack.packb(msg, use_bin_type=True)


def unpack_msg(data: bytes) -> Dict[str, Any]:
    """
    将 msgpack 二进制字节串解码为消息字典 (供 WebSocket receive_bytes 接收)

    :param data: msgpack 编码的字节串
    :type data: bytes
    :return: 解码后的消息字典
    :rtype: Dict[str, Any]
    """
    return msgpack.unpackb(data, raw=False, strict_map_key=False)


def build_envelope(
    msg_type: str,
    code: int = 0,
    msg: str = "ok",
    data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    构造服务端统一响应信封 {type, code, msg, data, v}

    与 HTTP ApiResponse{code, msg, data} 心智对齐: code=0 成功, 非 0 为 ErrorCode;
    成功时 data 为业务负载, 失败时 data 为 None。

    :param msg_type: 消息语义类型 (MSG_TYPE_AUTH / MSG_TYPE_REPLY / MSG_TYPE_PONG)
    :type msg_type: str
    :param code: 业务码, 0=成功, 非 0 取 core/constants.py:ErrorCode
    :type code: int
    :param msg: 人类可读描述, 成功默认 "ok"
    :type msg: str
    :param data: 业务负载字典, 失败时传 None
    :type data: Optional[Dict[str, Any]]
    :return: 统一信封字典 (未编码, 需经 pack_msg 编码后发送)
    :rtype: Dict[str, Any]
    """
    return {
        "type": msg_type,
        "code": code,
        "msg": msg,
        "data": data,
        "v": WS_PROTOCOL_VERSION,
    }
