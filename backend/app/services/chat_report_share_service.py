#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_report_share_service.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 聊天分析报告分享服务 — Markdown 渲染独立 HTML 上传 COS（token 即文件名，不可猜测链接），
#        Redis 双向键记录 token（30 天 TTL），支持重生成失效与企微链接推送

import hashlib
import html
import json
import secrets
from datetime import date
from typing import Dict, Optional, Tuple

import markdown
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis_client
from app.core.wecom_app_client import send_markdown_to_configured
from app.repositories.chat_analysis_report import ChatAnalysisReportRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_analysis_report import SLOT_LABELS
from app.services.file_record_service import cleanup_if_zero
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger

# Redis 键：报告 → token（重生成时定位旧 token）
_SHARE_REPORT_KEY = "share:report:{date}:{slot}"
# Redis 键：token → 分享详情 JSON（失效/清理时定位 COS 对象与文件资产）
_SHARE_TOKEN_KEY = "share:token:{token}"

# COS 模块名（对象 key: ai-customer-service/{module}/{today}/{md5}-{file_name}）
_COS_MODULE = "chat-analysis-report"

_HTML_SKELETON = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{ margin: 0; padding: 12px; background: #f5f6f7; color: #1f2329;
  font: 15px/1.7 -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }}
.report {{ max-width: 860px; margin: 0 auto; background: #fff; border-radius: 8px;
  padding: 16px 14px; box-shadow: 0 1px 3px rgba(0,0,0,.06); overflow-x: auto; }}
h1 {{ font-size: 20px; }} h2 {{ font-size: 17px; border-left: 4px solid #3370ff; padding-left: 8px; }}
h3 {{ font-size: 15px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; display: block; overflow-x: auto; }}
th, td {{ border: 1px solid #dee0e3; padding: 6px 8px; text-align: left; white-space: nowrap; }}
th {{ background: #f0f1f3; }}
code {{ background: #f0f1f3; padding: 1px 4px; border-radius: 3px; font-size: 13px; }}
pre {{ background: #f0f1f3; padding: 10px; border-radius: 6px; overflow-x: auto; }}
blockquote {{ margin: 8px 0; padding: 4px 12px; border-left: 3px solid #dee0e3; color: #646a73; }}
</style>
</head>
<body><div class="report">{content}</div></body>
</html>
"""


def render_report_html(report_markdown: str, title: str) -> str:
    """
    将报告 Markdown 渲染为独立静态 HTML（内联 CSS，适配企微移动端窄屏）。
    先对源文本做 HTML 转义再渲染，防止消息内容中的原始 HTML 注入（XSS）。
    :param report_markdown: 报告 Markdown 全文
    :type report_markdown: str
    :param title: 页面标题
    :type title: str
    :return: 完整 HTML 文档字符串
    :rtype: str
    """
    content = markdown.markdown(html.escape(report_markdown, quote=False), extensions=["tables", "fenced_code"])
    return _HTML_SKELETON.format(title=html.escape(title), content=content)


def _extract_cos_key(access_url: str) -> str:
    """
    从 COS 访问 URL 提取对象 Key（service 层不依赖 endpoint 层，与 chat_image_service 同模式）。
    :param access_url: COS 访问 URL
    :type access_url: str
    :return: COS 对象 Key
    :rtype: str
    """
    return access_url.split("myqcloud.com/", 1)[-1]


class ChatReportShareService:
    """聊天分析报告分享：签发/复用链接、失效清理、企微推送。"""

    def __init__(self, db: AsyncSession) -> None:
        """
        初始化分享服务。
        :param db: 异步数据库会话
        :type db: AsyncSession
        """
        self.db = db
        self.report_repo = ChatAnalysisReportRepository(db)
        self.file_record_repo = FileRecordRepository(db)

    @staticmethod
    def _ttl_seconds() -> int:
        """
        分享 token 有效期（秒），取配置 REPORT_SHARE_TOKEN_TTL_DAYS。
        :return: TTL 秒数
        :rtype: int
        """
        return int(get_settings().REPORT_SHARE_TOKEN_TTL_DAYS) * 86400

    async def create_or_reuse(self, report_date: str, time_slot: str) -> Tuple[str, bool]:
        """
        签发或复用分享链接：Redis 命中既有 token 直接返回，否则渲染 HTML 上传 COS 并登记 file_record。
        :param report_date: 报告日期 ISO 字符串
        :type report_date: str
        :param time_slot: 时段 day/evening/night
        :type time_slot: str
        :return: (分享链接, 是否复用既有 token)
        :rtype: Tuple[str, bool]
        """
        redis = await get_redis_client(0)
        report_key = _SHARE_REPORT_KEY.format(date=report_date, slot=time_slot)
        token = await redis.get(report_key)
        if token:
            cached = await redis.get(_SHARE_TOKEN_KEY.format(token=token))
            if cached:
                share_url = json.loads(cached).get("share_url")
                if share_url:
                    logger.info("报告分享复用既有 token: {} {}", report_date, time_slot)
                    return share_url, True

        report = await self.report_repo.get_by_date_and_slot(date.fromisoformat(report_date), time_slot)
        if report is None or report.status != "succeeded" or not report.report_markdown:
            raise AppException(
                code=ErrorCode.NOT_FOUND,
                message=f"{report_date} {time_slot} 报告尚未生成成功，无法分享",
                status_code=404,
            )

        token = secrets.token_urlsafe(32)
        slot_label = SLOT_LABELS.get(time_slot, time_slot)
        title = f"聊天记录分析报告 {report_date} {slot_label}"
        data = render_report_html(report.report_markdown, title).encode("utf-8")
        file_md5 = hashlib.md5(data).hexdigest()
        file_name = f"chat_analysis_{report_date}_{time_slot}_{token}.html"

        result = await get_cos_uploader().upload_bytes(
            data=data,
            module_name=_COS_MODULE,
            file_name=file_name,
            file_md5=file_md5,
            content_type="text/html; charset=utf-8",
        )
        share_url = result.access_url
        cos_key = _extract_cos_key(share_url)

        file_record = await self.file_record_repo.insert(
            uploader="system",
            file_name=file_name,
            file_size_kb=max(1, (len(data) + 1023) // 1024),
            file_md5=file_md5,
            ref_count=1,
            file_key=cos_key,
            download_url=share_url,
            upload_source=3,
            upload_status=3,
            file_type="html",
            business_module=_COS_MODULE,
        )
        # commit 前取主键：commit 后 ORM 对象 expire，再访问属性会触发懒加载 MissingGreenlet
        file_record_id = file_record.id
        await self.db.commit()

        ttl = self._ttl_seconds()
        token_value = json.dumps(
            {
                "cos_key": cos_key,
                "file_record_id": file_record_id,
                "share_url": share_url,
                "date": report_date,
                "slot": time_slot,
            },
            ensure_ascii=False,
        )
        await redis.set(_SHARE_TOKEN_KEY.format(token=token), token_value, ex=ttl)
        await redis.set(report_key, token, ex=ttl)
        logger.info("报告分享签发新链接: {} {} -> {}", report_date, time_slot, share_url)
        return share_url, False

    async def invalidate(self, report_date: str, time_slot: str) -> None:
        """
        使既有分享失效（报告重生成成功后调用）：删 Redis 双向键 → 事务内递减引用 → 事务外物理清理。
        任何异常仅记告警日志，不阻断报告生成主流程。
        :param report_date: 报告日期 ISO 字符串
        :type report_date: str
        :param time_slot: 时段 day/evening/night
        :type time_slot: str
        :return: None
        :rtype: None
        """
        try:
            redis = await get_redis_client(0)
            report_key = _SHARE_REPORT_KEY.format(date=report_date, slot=time_slot)
            token = await redis.get(report_key)
            if not token:
                return
            cached = await redis.get(_SHARE_TOKEN_KEY.format(token=token))
            conn = await redis.get_conn()
            await conn.delete(report_key, _SHARE_TOKEN_KEY.format(token=token))

            file_record_id: Optional[int] = None
            if cached:
                file_record_id = json.loads(cached).get("file_record_id")
            if file_record_id:
                await self.file_record_repo.decrement_ref_returning(file_record_id)
                await self.db.commit()
                await cleanup_if_zero(self.db, file_record_id)
            logger.info("报告分享已失效: {} {} token={}", report_date, time_slot, token[:8])
        except Exception as exc:  # noqa: BLE001 — 失效失败不阻断报告生成
            logger.warning("报告分享失效失败（忽略，由过期清理任务兜底）: {} {} err={}", report_date, time_slot, exc)

    async def send_share_push(self, report_date: str, time_slot: str, share_url: str) -> None:
        """
        经企微推送分享链接给配置接收人；推送失败仅记告警，不抛异常。
        :param report_date: 报告日期 ISO 字符串
        :type report_date: str
        :param time_slot: 时段 day/evening/night
        :type time_slot: str
        :param share_url: 已签发的分享链接
        :type share_url: str
        :return: None
        :rtype: None
        """
        slot_label = SLOT_LABELS.get(time_slot, time_slot)
        content = "\n".join(
            [
                "### 聊天记录分析报告",
                f"> 日期：{report_date}",
                f"> 时段：{slot_label}",
                f"[点击查看完整报告]({share_url})",
            ]
        )
        result = await send_markdown_to_configured(content)
        if not result.ok:
            logger.warning("报告分享链接推送失败（链接已签发）: {} {} errmsg={}", report_date, time_slot, result.errmsg)

    async def push(self, report_date: str, time_slot: str) -> str:
        """
        签发（或复用）分享链接并推送；推送失败仅记告警，仍返回链接。
        :param report_date: 报告日期 ISO 字符串
        :type report_date: str
        :param time_slot: 时段 day/evening/night
        :type time_slot: str
        :return: 分享链接
        :rtype: str
        """
        share_url, _ = await self.create_or_reuse(report_date, time_slot)
        await self.send_share_push(report_date, time_slot, share_url)
        return share_url


def build_aggregate_push_content(items: Dict[str, str], report_date: str) -> str:
    """
    构造多时段汇总推送 markdown（每日定时任务用）。
    :param items: 时段 → 分享链接 映射
    :type items: Dict[str, str]
    :param report_date: 报告日期 ISO 字符串
    :type report_date: str
    :return: 汇总推送 markdown
    :rtype: str
    """
    lines = ["### 聊天记录分析报告", f"> 日期：{report_date}"]
    for slot, url in items.items():
        lines.append(f"[{SLOT_LABELS.get(slot, slot)}报告]({url})")
    return "\n".join(lines)
