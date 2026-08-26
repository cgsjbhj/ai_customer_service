#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: report_share_page.py
# @Author: 万思磊
# @Date: 2026/8/26
# @Desc: 报告分享页渲染接口 — GET /share/report/{token}，免登录（企微浏览器点开链接直连场景，
#        属页面型 GET 例外，与数据 API 的 POST 规范区分）。校验 Redis token 后代理 COS 静态 HTML
#        以 text/html 返回，移动端直接渲染不触发下载；token 失效返回友好提示页。

import html
import json

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response

from app.core.redis import get_redis_client
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger

router = APIRouter(tags=["share"])

# Redis 键：token → 分享详情 JSON（与 chat_report_share_service 共用约定）
_SHARE_TOKEN_KEY = "share:token:{token}"

_MSG_PAGE_STYLE = (
    'margin:0;background:#f5f7f9;color:#1f2937;font:14px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;'
)


def _message_page(status_code: int, message: str) -> HTMLResponse:
    """
    构造极简提示页（链接失效/读取失败，面向浏览器而非 Axios，不走全局 JSON 异常体系）。
    :param status_code: HTTP 状态码
    :type status_code: int
    :param message: 提示文案（内部转义）
    :type message: str
    :return: HTML 响应
    :rtype: HTMLResponse
    """
    body = (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>聊天分析报告</title></head>"
        f'<body style="{_MSG_PAGE_STYLE}">'
        f'<div style="max-width:600px;margin:80px auto;text-align:center;color:#6b7280">{html.escape(message)}</div>'
        "</body></html>"
    )
    return HTMLResponse(content=body, status_code=status_code, headers={"Cache-Control": "no-cache"})


@router.get("/share/report/{token}")
async def view_share_report(token: str) -> Response:
    """
    渲染分享报告页：token 查 Redis 定位 COS 对象并代理返回静态 HTML。
    :param token: 分享 token（不可猜测随机串）
    :type token: str
    :return: 200 HTML 报告页；404 失效提示页；500 读取失败提示页
    :rtype: Response
    """
    redis = await get_redis_client(0)
    cached = await redis.get(_SHARE_TOKEN_KEY.format(token=token))
    cos_key = None
    if cached:
        cos_key = json.loads(cached).get("cos_key")
    if not cos_key:
        return _message_page(404, "链接已失效或过期")

    try:
        data = await get_cos_uploader().download_bytes(cos_key)
    except Exception:  # noqa: BLE001 — 读取失败转友好提示页，不外抛堆栈
        logger.exception("分享页 COS 读取失败 token={} cos_key={}", token[:8], cos_key)
        return _message_page(500, "报告读取失败，请稍后重试")
    return Response(
        content=data,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )
