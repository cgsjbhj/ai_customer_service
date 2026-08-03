#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_api_client.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 企微应用消息 HTTP 客户端 — 仅负责 gettoken / message.send 纯 HTTP 调用

from typing import Any, Dict, Optional

import httpx

# 企业微信 API 基础地址
WECOM_API_BASE = "https://qyapi.weixin.qq.com/cgi-bin"


async def get_token(corpid: str, secret: str, timeout: float = 10.0) -> Dict[str, Any]:
    """
    获取应用 access_token。
    :param corpid: 企业 corpid
    :param secret: 应用 secret
    :param timeout: HTTP 超时（秒）
    :return: 企微返回体 {access_token, expires_in, errcode, errmsg}
    :rtype: Dict[str, Any]
    """
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(
            f"{WECOM_API_BASE}/gettoken",
            params={"corpid": corpid, "corpsecret": secret},
        )
        resp.raise_for_status()
        return resp.json()


async def send_message(access_token: str, body: Dict[str, Any], timeout: float = 15.0) -> Dict[str, Any]:
    """
    发送应用消息。
    :param access_token: access_token
    :param body: 消息体（含 touser/msgtype/agentid/...）
    :param timeout: HTTP 超时（秒）
    :return: 企微返回体 {errcode, errmsg, ...}
    :rtype: Dict[str, Any]
    """
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            f"{WECOM_API_BASE}/message/send",
            params={"access_token": access_token},
            json=body,
        )
        resp.raise_for_status()
        return resp.json()
