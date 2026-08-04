#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: yjy_adapter.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: 有机云适配器 — login 鉴权 + token Redis 缓存 + 发送文本/图片消息 + 401 重试
import json
import time
from typing import Any, Dict, Union
import uu
import uuid

import httpx

from app.adapters.base import BaseAdapter
from app.core.redis import get_redis_client
from utils.logger_setup import logger

_TOKEN_CACHE_KEY = "adapter:token:{robot_key}"
_AUTH_PATH = "/robotapi/client/auth"
_SEND_PATH = "/wxworkapi/message/exchange"
_MAX_401_RETRY = 3
_AUTH_ERROR_CODE = 1000


class YJYAdapter(BaseAdapter):
    """有机云适配器。"""

    def _api_url(self, path: str) -> str:
        """
        拼接完整 API URL
        :param path: API 路径
        :type path: str
        :return: 完整 URL
        :rtype: str
        """
        base = self.config["api_base_url"].rstrip("/")
        return f"{base}{path}"

    def _token_cache_key(self) -> str:
        """
        获取当前 robot_key 对应的 token 缓存 key
        :return: Redis key
        :rtype: str
        """
        return _TOKEN_CACHE_KEY.format(robot_key=self.robot_key)

    async def login(self) -> Union[str, bool]:
        """
        登录有机云获取 accessToken，优先从 Redis 缓存读取
        :return: accessToken
        :rtype: Union[str, bool]
        """
        redis_client = await get_redis_client()
        cache_key = self._token_cache_key()

        cached = await redis_client.get(cache_key)
        if cached:
            try:
                token_data = json.loads(cached)
                if token_data.get("expireAt", 0) > int(time.time()):
                    return token_data["accessToken"]
            except (json.JSONDecodeError, KeyError):
                pass

        url = self._api_url(_AUTH_PATH)
        payload = {"accessKey": self.config["access_key"], "accessSecret": self.config["access_secret"]}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        if data.get("code") != "0":
            logger.error(f"有机云登录失败: data={data}")
            return False
        data = data.get("data", {})
        token = data["accessToken"]
        expire_minutes = data.get("expireMinutes", 120)
        # 减去1分钟保证冗余
        expire_at = int(time.time()) + expire_minutes * 60 - 60
        token_data = json.dumps({"accessToken": token, "expireAt": expire_at})
        await redis_client.set(cache_key, token_data, ex=expire_minutes * 60)

        logger.info("有机云 token 已刷新: robot_key={}".format(self.robot_key))
        return token

    async def send_message(
        self,
        content: str,
        conversation_id: str,
        is_group_chat: bool,
        msg_type: str,
        pic: str = "",
    ) -> bool:
        """
        发送消息到有机云
        :param content: 文本内容
        :type content: str
        :param conversation_id: 外部会话 ID
        :type conversation_id: str
        :param is_group_chat: 是否群聊
        :type is_group_chat: bool
        :param msg_type: text / image
        :type msg_type: str
        :param pic: 图片 URL (msg_type=image 时)
        :type pic: str
        :return: 成功返回 True
        :rtype: bool
        """
        body: Dict[str, Any] = {
            "type": "robot.msg.send",
            "friends": [conversation_id],
            "robotKey": self.robot_key,
            "messageId": f"gm-{uuid.uuid4()}",
        }
        if msg_type == "image":
            body["pic"] = pic
        else:
            body["content"] = content

        url = self._api_url(_SEND_PATH)
        return await self._send_with_retry(url, body, _MAX_401_RETRY)

    async def _send_with_retry(self, url: str, body: Dict[str, Any], retries: int) -> bool:
        """
        发送消息并在 401 时重试 (调用 login 刷新 token)
        :param url: 消息发送 URL
        :type url: str
        :param body: 请求体
        :type body: Dict[str, Any]
        :param retries: 剩余重试次数
        :type retries: int
        :return: 成功返回 True
        :rtype: bool
        """
        for attempt in range(retries + 1):
            token = await self.login()
            if token is False:
                continue
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    url,
                    json=body,
                    headers={"token": token},
                )
                resp_data = resp.json()
                code = resp_data.get("code", -1)

            if code == "202":
                return True
            if code == _AUTH_ERROR_CODE and attempt < retries:
                redis_client = await get_redis_client()
                await redis_client.set(self._token_cache_key(), "", ex=1)
                logger.warning(
                    "有机云 401 重试: robot_key={}, attempt={}/{}".format(
                        self.robot_key, attempt + 1, retries
                    )
                )
                continue
            logger.error(
                "有机云发送失败: robot_key={}, code={}, msg={}".format(
                    self.robot_key, code, resp_data.get("msg", "")
                )
            )
            return False

        return False
