#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_webhook_client.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 企微群机器人 webhook 发送器（项目首个出站 webhook 通道, spec: timeout-admin-group-push）：
#        markdown 消息 POST；失败返回 False 不抛（管理群推送属次要语义, 失败隔离）。

from typing import Optional

import httpx

from utils.logger_setup import logger

# 群机器人 markdown 上限 4096 字节, 留余量
_MAX_CONTENT_BYTES = 4000

_client: Optional[httpx.AsyncClient] = None


def _truncate(content: str) -> str:
    """
    按字节上限截断（不产生半截多字节字符）。

    :param content: markdown 内容
    :type content: str
    :return: 截断后内容
    :rtype: str
    """
    encoded = content.encode("utf-8")
    if len(encoded) <= _MAX_CONTENT_BYTES:
        return content
    return encoded[:_MAX_CONTENT_BYTES].decode("utf-8", errors="ignore") + "…"


async def _get_client() -> httpx.AsyncClient:
    """
    进程内懒加载复用 httpx 客户端。

    :return: httpx 异步客户端
    :rtype: httpx.AsyncClient
    """
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=10)
    return _client


async def send_group_markdown(webhook_url: str, content: str) -> bool:
    """
    发送群机器人 markdown 消息；非 200 / errcode≠0 / 异常均返回 False 并记日志（不抛）。

    :param webhook_url: 群机器人 webhook 地址
    :type webhook_url: str
    :param content: markdown 内容
    :type content: str
    :return: 是否成功
    :rtype: bool
    """
    try:
        client = await _get_client()
        resp = await client.post(webhook_url, json={"msgtype": "markdown", "markdown": {"content": _truncate(content)}})
        data = resp.json() if resp.status_code == 200 else {}
        if resp.status_code == 200 and data.get("errcode") == 0:
            return True
        logger.bind(status=resp.status_code, errcode=data.get("errcode")).warning("群机器人 webhook 发送失败")
        return False
    except Exception as exc:  # noqa: BLE001  次要通道失败隔离
        logger.bind(error=str(exc)).warning("群机器人 webhook 发送异常")
        return False


async def close_webhook_client() -> None:
    """
    关闭进程内 httpx 客户端（进程退出钩子用）。

    :return: None
    :rtype: None
    """
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None
