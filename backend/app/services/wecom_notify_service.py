#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_notify_service.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 企微应用消息推送编排 — 拿 token + 发 markdown；失败仅 warning，不抛

from typing import Any, Dict, List

from app.core.config import settings
from app.models.chat_analysis_report import ChatAnalysisReport
from app.utils import wecom_api_client
from app.utils.wecom_token_cache import get_access_token, invalidate
from utils.logger_setup import logger

# 企微 markdown 消息内容上限（字节），超出截断
_WECOM_MARKDOWN_MAX_BYTES = 4000


class WecomNotifyError(Exception):
    """企微推送业务异常。"""


def _truncate_markdown(content: str) -> str:
    """企微 markdown 内容长度上限截断（按 UTF-8 字节）。"""
    encoded = content.encode("utf-8")
    if len(encoded) <= _WECOM_MARKDOWN_MAX_BYTES:
        return content
    truncated = encoded[: _WECOM_MARKDOWN_MAX_BYTES - 20].decode("utf-8", errors="ignore")
    return truncated + "\n\n...(内容过长已截断，完整报告见系统页面)"


async def send_report_markdown(report: ChatAnalysisReport) -> Dict[str, Any]:
    """
    把报告 Markdown 全文通过企微应用消息推送给配置的接收人列表。
    推送失败仅 warning 日志，不抛异常（不阻塞报告生成）。

    :param report: 报告 ORM 实例（需含 report_markdown / time_slot）
    :return: 企微 message/send 返回体（失败返回空 dict）
    :rtype: Dict[str, Any]
    """
    if not settings.WEWORK_BOT_AGENT_ID or not settings.WEWORK_BOT_SECRET:
        logger.warning("企微推送跳过：未配置 WEWORK_BOT_AGENT_ID / WEWORK_BOT_SECRET")
        return {}
    receivers: List[str] = settings.WEWORK_BOT_RECEIVERS or []
    if not receivers:
        logger.warning("企微推送跳过：接收人列表为空")
        return {}

    markdown = report.report_markdown or ""
    if not markdown:
        logger.warning(f"企微推送跳过：报告 Markdown 为空 date={report.report_date}")
        return {}
    markdown = _truncate_markdown(markdown)

    try:
        token = await get_access_token(settings.WEWORK_CORPID, settings.WEWORK_BOT_SECRET)
    except Exception as exc:
        logger.warning(f"企微推送获取 token 失败 date={report.report_date} slot={report.time_slot} error={exc}")
        return {}

    body = {
        "touser": "|".join(receivers),
        "msgtype": "markdown",
        "agentid": settings.WEWORK_BOT_AGENT_ID,
        "markdown": {"content": markdown},
    }
    try:
        resp = await wecom_api_client.send_message(token, body)
        if resp.get("errcode", 0) != 0:
            # token 失效则清缓存，下次重取
            if resp.get("errcode") in (40014, 42001):
                invalidate(settings.WEWORK_CORPID, settings.WEWORK_BOT_SECRET)
            logger.warning(
                f"企微推送失败 date={report.report_date} slot={report.time_slot} "
                f"errcode={resp.get('errcode')} errmsg={resp.get('errmsg')}"
            )
            return resp
        logger.info(f"企微推送成功 date={report.report_date} slot={report.time_slot} receivers={receivers}")
        return resp
    except Exception as exc:
        logger.warning(
            f"企微推送异常 date={report.report_date} slot={report.time_slot} error={type(exc).__name__}: {exc}"
        )
        return {}
