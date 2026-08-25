#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_app_client.py
# @Author: 金松
# @Date: 2026/8/25
# @Desc: 企微自建应用消息推送客户端（进程内单例）— token 管理 + 连接池复用 + 接收人三态寻址

import asyncio
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings
from utils.logger_setup import logger

# 企微 API 基础地址
_WECOM_API_BASE = "https://qyapi.weixin.qq.com/cgi-bin"
# text/markdown 内容 UTF-8 字节上限（官方限制，超出将被企微拒绝）
_WECOM_CONTENT_MAX_BYTES = 2048
# token 过期前 5 分钟主动刷新
_TOKEN_REFRESH_MARGIN = 300
# token 失效错误码：40014 不合法 / 42001 已过期
_TOKEN_INVALID_ERRCODES = (40014, 42001)


@dataclass
class WecomSendResult:
    """企微应用消息发送结构化结果。

    :ivar ok: 发送是否成功（errcode == 0）
    :ivar errcode: 企微返回码；网络异常等未到达企微的情况置 -1
    :ivar errmsg: 错误描述
    :ivar invalid_users: 部分接收人无效时解析出的无效 userid 列表
    :ivar msgid: 消息 id（用于撤回），失败时为 None
    """

    ok: bool
    errcode: int
    errmsg: str
    invalid_users: List[str] = field(default_factory=list)
    msgid: Optional[str] = None


def _truncate(content: str) -> str:
    """按 UTF-8 字节 2048 上限截断（多字节字符不切断），超出时尾部追加省略提示。

    :param content: 原始内容
    :type content: str
    :return: 截断后的内容
    :rtype: str
    """
    encoded = content.encode("utf-8")
    if len(encoded) <= _WECOM_CONTENT_MAX_BYTES:
        return content
    suffix = "\n\n...(内容过长已截断)"
    budget = _WECOM_CONTENT_MAX_BYTES - len(suffix.encode("utf-8"))
    truncated = encoded[:budget].decode("utf-8", errors="ignore")
    return truncated + suffix


class WecomAppClient:
    """企微自建应用消息推送客户端。

    进程内经 get_wecom_client() 获取单例；持有复用的 httpx.AsyncClient 连接池
    与 access_token 缓存（提前 5 分钟刷新，asyncio.Lock 防并发刷新，
    40014/42001 失效后 invalidate 并立即重试 1 次）。
    """

    def __init__(self, corpid: str, agent_id: str, secret: str) -> None:
        """
        初始化（仅存参数，不建连；连接在首次发送时惰性创建）。

        :param corpid: 企业 corpid
        :param agent_id: 应用 AgentId
        :param secret: 应用 Secret
        """
        self._corpid = corpid
        self._agent_id = agent_id
        self._secret = secret
        self._http: Optional[httpx.AsyncClient] = None
        self._http_lock = asyncio.Lock()
        self._token: Optional[str] = None
        self._token_expire_at: float = 0.0
        self._token_lock = asyncio.Lock()

    # ---- HTTP 连接池 ----

    async def _ensure_http(self) -> httpx.AsyncClient:
        """惰性创建复用的 httpx.AsyncClient（asyncio.Lock 双检）。"""
        if self._http is not None:
            return self._http
        async with self._http_lock:
            if self._http is None:
                self._http = httpx.AsyncClient(timeout=15.0)
                logger.info("企微推送 HTTP 连接池已创建")
            return self._http

    # ---- token 管理 ----

    async def _get_token(self) -> str:
        """获取（必要时刷新）access_token，提前 5 分钟主动刷新，并发刷新由锁串行化。

        :return: access_token
        :rtype: str
        :raises RuntimeError: gettoken 返回 errcode 非 0
        """
        if self._token is not None and self._token_expire_at - time.time() > _TOKEN_REFRESH_MARGIN:
            return self._token
        async with self._token_lock:
            if self._token is not None and self._token_expire_at - time.time() > _TOKEN_REFRESH_MARGIN:
                return self._token
            client = await self._ensure_http()
            resp = (
                await client.get(
                    f"{_WECOM_API_BASE}/gettoken",
                    params={"corpid": self._corpid, "corpsecret": self._secret},
                )
            ).json()
            if resp.get("errcode", 0) != 0:
                raise RuntimeError(f"企微获取 access_token 失败: {resp.get('errmsg')} (errcode={resp.get('errcode')})")
            self._token = resp["access_token"]
            self._token_expire_at = time.time() + int(resp.get("expires_in", 7200))
            return self._token

    def _invalidate_token(self) -> None:
        """使 token 缓存失效（发送遇 40014/42001 时调用，强制下次重取）。"""
        self._token = None
        self._token_expire_at = 0.0

    # ---- 发送 ----

    async def _send_with_retry(self, body: Dict[str, Any]) -> WecomSendResult:
        """发送消息体，token 失效自动重试 1 次；网络异常不向上抛。

        :param body: message/send 请求体
        :type body: Dict[str, Any]
        :return: 结构化发送结果
        :rtype: WecomSendResult
        """
        client = await self._ensure_http()
        for attempt in range(2):
            try:
                token = await self._get_token()
                resp = (
                    await client.post(
                        f"{_WECOM_API_BASE}/message/send",
                        params={"access_token": token},
                        json=body,
                    )
                ).json()
            except Exception as exc:
                logger.warning(f"企微推送异常: {type(exc).__name__}: {exc}")
                return WecomSendResult(ok=False, errcode=-1, errmsg=f"{type(exc).__name__}: {exc}")

            errcode = int(resp.get("errcode", 0))
            if errcode == 0:
                result = WecomSendResult(
                    ok=True,
                    errcode=0,
                    errmsg=resp.get("errmsg", "ok"),
                    msgid=resp.get("msgid"),
                )
                # 部分接收人无效：发送仍执行，解析无效列表记 warning
                invalid = resp.get("invaliduser") or ""
                result.invalid_users = [u for u in invalid.split("|") if u]
                if result.invalid_users:
                    logger.warning(f"企微推送部分接收人无效: invaliduser={result.invalid_users}")
                for key in ("invalidparty", "invalidtag", "unlicenseduser"):
                    if resp.get(key):
                        logger.warning(f"企微推送 {key}={resp[key]}")
                return result

            if errcode in _TOKEN_INVALID_ERRCODES and attempt == 0:
                logger.warning(f"企微 token 失效 (errcode={errcode})，失效重试")
                self._invalidate_token()
                continue

            logger.warning(f"企微推送失败: errcode={errcode} errmsg={resp.get('errmsg')}")
            return WecomSendResult(ok=False, errcode=errcode, errmsg=str(resp.get("errmsg", "")))

        return WecomSendResult(ok=False, errcode=-1, errmsg="unreachable")

    def _build_body(
        self,
        msgtype: str,
        content: str,
        to_user: Optional[List[str]],
        to_party: Optional[List[str]],
        to_tag: Optional[List[str]],
    ) -> Optional[Dict[str, Any]]:
        """组装 message/send 请求体；接收人全空时返回 None（跳过推送）。

        :param msgtype: 消息类型 text / markdown
        :param content: 消息内容（已截断）
        :param to_user: 成员 userid 列表，支持 @all
        :param to_party: 部门 partyid 列表
        :param to_tag: 标签 tagid 列表
        :return: 请求体；接收人全空返回 None
        :rtype: Optional[Dict[str, Any]]
        """
        users = [u for u in (to_user or []) if u]
        parties = [p for p in (to_party or []) if p]
        tags = [t for t in (to_tag or []) if t]

        body: Dict[str, Any] = {"msgtype": msgtype, "agentid": int(self._agent_id)}
        if "@all" in users:
            body["touser"] = "@all"
        else:
            if users:
                body["touser"] = "|".join(users)
            if parties:
                body["toparty"] = "|".join(parties)
            if tags:
                body["totag"] = "|".join(tags)

        if "touser" not in body and "toparty" not in body and "totag" not in body:
            return None
        body[msgtype] = {"content": content}
        return body

    async def send_text(
        self,
        to_user: Optional[List[str]] = None,
        to_party: Optional[List[str]] = None,
        to_tag: Optional[List[str]] = None,
        content: str = "",
    ) -> WecomSendResult:
        """发送文本消息（2048 字节截断；失败不抛，返回结构化结果）。

        :param to_user: 成员 userid 列表，支持 @all
        :param to_party: 部门 partyid 列表
        :param to_tag: 标签 tagid 列表
        :param content: 文本内容
        :return: 结构化发送结果
        :rtype: WecomSendResult
        """
        return await self._send_common("text", to_user, to_party, to_tag, content)

    async def send_markdown(
        self,
        to_user: Optional[List[str]] = None,
        to_party: Optional[List[str]] = None,
        to_tag: Optional[List[str]] = None,
        content: str = "",
    ) -> WecomSendResult:
        """发送 markdown 消息（2048 字节截断；失败不抛，返回结构化结果）。

        :param to_user: 成员 userid 列列表，支持 @all
        :param to_party: 部门 partyid 列表
        :param to_tag: 标签 tagid 列表
        :param content: markdown 内容
        :return: 结构化发送结果
        :rtype: WecomSendResult
        """
        return await self._send_common("markdown", to_user, to_party, to_tag, content)

    async def _send_common(
        self,
        msgtype: str,
        to_user: Optional[List[str]],
        to_party: Optional[List[str]],
        to_tag: Optional[List[str]],
        content: str,
    ) -> WecomSendResult:
        """text/markdown 共用发送路径：截断 → 组装 → 校验 → 发送。"""
        body = self._build_body(msgtype, _truncate(content), to_user, to_party, to_tag)
        if body is None:
            logger.warning("企微推送跳过：接收人（成员/部门/标签）均为空")
            return WecomSendResult(ok=False, errcode=-1, errmsg="no receivers")
        return await self._send_with_retry(body)

    async def close(self) -> None:
        """关闭 HTTP 连接池（各进程入口 shutdown 阶段调用）。"""
        if self._http is not None:
            await self._http.aclose()
            self._http = None
            logger.info("企微推送 HTTP 连接池已关闭")


# ---- 模块级单例（threading.Lock 双检，对齐 LLMClient/RedisClient 惯例） ----

_instance: Optional[WecomAppClient] = None
_instance_lock = threading.Lock()


def get_wecom_client() -> WecomAppClient:
    """获取 WecomAppClient 进程内单例（参数由 settings 注入）。

    :return: WecomAppClient 实例
    :rtype: WecomAppClient
    """
    global _instance
    if _instance is None:
        with _instance_lock:
            if _instance is None:
                logger.info(
                    f"初始化 WecomAppClient: corpid={settings.WEWORK_CORPID} agentid={settings.WEWORK_BOT_AGENT_ID}"
                )
                _instance = WecomAppClient(
                    corpid=settings.WEWORK_CORPID,
                    agent_id=settings.WEWORK_BOT_AGENT_ID,
                    secret=settings.WEWORK_BOT_SECRET,
                )
    return _instance


async def close_wecom_client() -> None:
    """关闭单例连接池并置空实例（幂等，未初始化时安全）。"""
    global _instance
    client = _instance
    _instance = None
    if client is not None:
        await client.close()


def reset_wecom_client_for_test() -> None:
    """重置单例（测试隔离用，规避 pytest 跨事件循环复用连接）。"""
    global _instance
    _instance = None


async def send_markdown_to_configured(content: str) -> WecomSendResult:
    """按 settings 配置的接收人（成员 + 标签）发送 markdown 消息。

    未配置 agent_id/secret 时跳过并返回失败结果（不抛）。

    :param content: markdown 内容
    :type content: str
    :return: 结构化发送结果
    :rtype: WecomSendResult
    """
    if not settings.WEWORK_BOT_AGENT_ID or not settings.WEWORK_BOT_SECRET:
        logger.warning("企微推送跳过：未配置 WEWORK_BOT_AGENT_ID / WEWORK_BOT_SECRET")
        return WecomSendResult(ok=False, errcode=-1, errmsg="wecom bot not configured")
    return await get_wecom_client().send_markdown(
        to_user=settings.WEWORK_BOT_RECEIVERS,
        to_tag=[str(t) for t in settings.WEWORK_BOT_TAGS],
        content=content,
    )
