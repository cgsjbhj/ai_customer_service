#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wework_api.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 企微外部群管理 REST API 客户端
#        封装 access_token 获取（内存缓存 7200s，提前 300s 刷新）
#        以及外部群详情查询 POST /cgi-bin/externalcontact/groupchat/get
# from utils.logger_setup import logger
import logging
import time
from typing import Any, Dict, Optional, Union

import httpx

logger = logging.getLogger(__name__)

# access_token 缓存刷新余量（秒）
_TOKEN_REFRESH_MARGIN = 300
# access_token 默认有效期（秒）
_TOKEN_DEFAULT_TTL = 7200
# access_token 最小有效期（若 API 返回小于此值按此 TTL）
_TOKEN_MIN_TTL = 600


class WeworkAPI:
    """
    企微外部群管理 REST API 客户端
    负责 access_token 获取与缓存、外部群详情查询

    - access_token 在内存中缓存，跨请求复用
    - 有效期剩余 300s 时提前刷新
    - 使用 httpx.AsyncClient 发送异步请求
    """

    def __init__(self, corpid: str, corp_secret: str) -> None:
        """
        :param corpid: 企业 ID
        :param corp_secret: 外部群管理 API 对应应用的 Secret
        """
        self.base_url = "https://qyapi.weixin.qq.com"
        self._corpid = corpid
        self._corp_secret = corp_secret

        self._token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._client: Optional[httpx.AsyncClient] = None

    # ── 公开属性 ────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        """
        是否已配置 corpid 和 corp_secret
        :return: True 表示可调用 API
        :rtype: bool
        """
        return bool(self._corpid) and bool(self._corp_secret)

    # ── 客户端管理 ───────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        """
        获取或创建 httpx.AsyncClient 实例

        :return: httpx AsyncClient
        :rtype: httpx.AsyncClient
        """
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def close(self) -> None:
        """
        关闭 HTTP 客户端，释放连接

        :return: None
        :rtype: None
        """
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ── access_token ─────────────────────────────────

    async def get_access_token(self) -> str:
        """
        获取有效的 access_token
        优先使用缓存，过期或余量不足时自动刷新

        :return: access_token 字符串
        :rtype: str
        :raises RuntimeError: 未配置 corpid/corp_secret 时抛出
        :raises RuntimeError: API 返回错误时抛出
        """
        if not self.is_configured:
            raise RuntimeError("WeworkAPI 未配置 corpid/corp_secret")

        if self._is_token_valid():
            return self._token  # type: ignore[return-value]

        return await self._refresh_token()

    def _is_token_valid(self) -> bool:
        """
        检查缓存的 access_token 是否仍有效（有效期余量 > _TOKEN_REFRESH_MARGIN）

        :return: True 表示 token 仍可用
        :rtype: bool
        """
        if self._token is None:
            return False
        return time.time() + _TOKEN_REFRESH_MARGIN < self._token_expires_at

    async def _refresh_token(self) -> str:
        """
        从企微 API 获取新的 access_token

        :return: 新的 access_token
        :rtype: str
        :raises RuntimeError: API 返回错误码时抛出
        """
        client = await self._get_client()

        url = f"{self.base_url}/cgi-bin/gettoken"
        params = {"corpid": self._corpid, "corpsecret": self._corp_secret}

        response = await client.get(url, params=params)
        response.raise_for_status()

        data = response.json()

        if data.get("errcode") != 0:
            error_msg = f"获取 access_token 失败: {data}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        self._token = str(data.get("access_token", ""))
        expires_in = int(data.get("expires_in", _TOKEN_DEFAULT_TTL))
        expires_in = max(expires_in, _TOKEN_MIN_TTL)
        self._token_expires_at = time.time() + expires_in

        logger.info(f"access_token 刷新成功，有效期 {expires_in} 秒")
        return self._token

    # ── 群聊相关信息 http client ─────────────────────

    async def get_group_detail(self, chat_id: str, need_name: int = 1) -> Union[Dict[str, Any], bool]:
        """
        获取外部群聊详情

        API: POST /cgi-bin/externalcontact/groupchat/get

        :param chat_id: 群聊 ID
        :type chat_id: str
        :param need_name: 是否返回群名称 (1=返回, 0=不返回, 默认 1)
        :type need_name: int
        :return: group_chat 字段内容（含 chat_id/name/owner/member_list/admin_list 等）
        :rtype: Union[Dict[str, Any], bool]
        :raises RuntimeError: API 返回错误时抛出,获取其它已知问题
        """
        client = await self._get_client()
        token = await self.get_access_token()

        url = f"{self.base_url}/cgi-bin/externalcontact/groupchat/get"
        params = {"access_token": token}
        body = {"chat_id": chat_id, "need_name": need_name}

        response = await client.post(url, params=params, json=body)
        response.raise_for_status()

        data = response.json()
        errcode = data.get("errcode")
        if errcode == 90501:
            error_msg = f"获取群详情失败 (chat_id={chat_id}): 该群不是客户群"
            logger.warning(error_msg)
            return False
        elif errcode == 49008:
            error_msg = f"获取群详情失败 (chat_id={chat_id}): 该群已解散"
            logger.warning(error_msg)
            return False
        elif errcode == 92002:
            error_msg = f"获取群详情失败 (chat_id={chat_id}): 不允许跨企业调用"
            logger.warning(error_msg)
            return False
        elif data.get("errcode") != 0:
            error_msg = f"获取群详情失败 (chat_id={chat_id}): {data}"
            logger.warning(error_msg)
            raise RuntimeError(error_msg)

        return data.get("group_chat", {})


if __name__ == "__main__":
    import asyncio

    async def test_wework_api():
        corpid = "wwc7f5da12347880ac"
        corp_secret = "REDACTED"
        chat_id = "wr1_nqBgAAYJc-oTMRKv1eLXdlAVBYUA"

        api = WeworkAPI(corpid, corp_secret)

        try:
            token = await api.get_access_token()
            print(f"Access Token: {token}")

            group_detail = await api.get_group_detail(chat_id)
            print(f"Group Detail: {group_detail}")
        finally:
            await api.close()

    asyncio.run(test_wework_api())
