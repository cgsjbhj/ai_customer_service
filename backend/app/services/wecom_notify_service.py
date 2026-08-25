#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_notify_service.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 企微应用消息推送编排 — 经单例客户端按配置接收人（成员+标签）发 markdown；失败仅 warning，不抛

from typing import Any, Dict

from app.core.wecom_app_client import send_markdown_to_configured
from app.models.chat_analysis_report import ChatAnalysisReport
from utils.logger_setup import logger


async def send_report_markdown(report: ChatAnalysisReport) -> Dict[str, Any]:
    """
    把报告 Markdown 全文通过企微应用消息推送给配置的接收人（成员 + 标签）。
    推送失败仅 warning 日志，不抛异常（不阻塞报告生成）。

    :param report: 报告 ORM 实例（需含 report_markdown / time_slot）
    :return: 企微 message/send 返回体（失败返回空 dict）
    :rtype: Dict[str, Any]
    """
    markdown = report.report_markdown or ""
    if not markdown:
        logger.warning(f"企微推送跳过：报告 Markdown 为空 date={report.report_date}")
        return {}

    result = await send_markdown_to_configured(markdown)
    if result.ok:
        logger.info(f"企微推送成功 date={report.report_date} slot={report.time_slot} msgid={result.msgid}")
        return {"errcode": 0, "errmsg": "ok", "msgid": result.msgid}

    # 未配置 / 无接收人 / 网络异常 (errcode=-1) 及业务失败：客户端已记 warning，这里不重复抛
    if result.errcode != -1:
        logger.warning(
            f"企微推送失败 date={report.report_date} slot={report.time_slot} "
            f"errcode={result.errcode} errmsg={result.errmsg}"
        )
    return {}
