#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_report_share_service.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 聊天分析报告分享服务 — 结构化数据渲染独立 HTML 上传 COS（token 即文件名，不可猜测），
#        分享链接指向免登录渲染接口 /share/report/{token}，Redis 双向键记录 token（30 天 TTL），
#        支持重生成失效、渲染版本升级失效与企微链接推送

import hashlib
import json
import secrets
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.core.redis import get_redis_client
from app.repositories.chat_analysis_report import (
    DEFAULT_TOP_N,
    MONTH_SLOT,
    ChatAnalysisReportRepository,
)
from app.repositories.department import DepartmentRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_analysis_demand import (
    group_demands_by_owner_department,
    map_roomid_to_owner_departments,
)
from app.services.chat_analysis_report import SLOT_LABELS
from app.services.chat_report_share_html import render_share_html
from app.services.file_record_service import cleanup_if_zero
from app.services.report_push_service import push_report_markdown
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger

# Redis 键：报告 → token（重生成时定位旧 token）
_SHARE_REPORT_KEY = "share:report:{date}:{slot}"
# Redis 键：token → 分享详情 JSON（失效/清理时定位 COS 对象与文件资产）
_SHARE_TOKEN_KEY = "share:token:{token}"

# COS 模块名（对象 key: ai-customer-service/{module}/{today}/{md5}-{file_name}）
_COS_MODULE = "chat-analysis-report"

# 静态页超时会话清单嵌入上限（超出截断并在页面提示，控制 HTML 体积）
_MAX_TIMEOUT_ITEMS = 1000


def _timeout_event_dict(e: Any) -> Dict[str, Any]:
    """
    事件 ORM → 分享页清单条目字典（单日/月报共用映射）。

    :param e: ChatAnalysisReplyEvent
    :return: 清单条目字典
    :rtype: Dict[str, Any]
    """
    return {
        "roomid": e.roomid,
        "room_name": e.room_name,
        "customer_wx_user_id": e.customer_wx_user_id,
        "customer_name": e.customer_name,
        "question_content": e.question_content,
        "question_msgtime": e.question_msgtime,
        "reply_duration_seconds": e.reply_duration_seconds,
        "responder_type": e.responder_type,
        "staff_name": e.staff_name,
        "is_timeout": e.is_timeout,
    }


# 分享 HTML 渲染器版本：渲染逻辑变更时递增（初版隐式为 1）。缓存版本落后时旧链接自动失效并重渲染，
# 保证线上分享页展示与当前渲染器（及页面展示）一致
_RENDER_VERSION = 10  # v10: 纪要栏目按实施组分块折叠（默认首组展开）+ 类型/关键字筛选，旧链接自动失效重渲染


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

    async def _build_share_context(self, report: Any) -> Dict[str, Any]:
        """
        组装渲染上下文：报告 JSON 列 + 三个实时聚合查询（群回复/咨询量/超时会话）。
        空模块判定与 /chat-analysis/module-status 同口径，空模块值为 None 由渲染器整块省略。
        :param report: 已成功的报告 ORM
        :type report: Any
        :return: {"report_date", "slot_label", "monthly", "modules": {模块键: 数据或 None}}
        :rtype: Dict[str, Any]
        """
        report_date: date = report.report_date
        time_slot: str = report.time_slot
        overview = report.overview_json or {}
        snap = report.staff_snapshot_json or {}

        has_timeout = (int(overview.get("timeout_count", 0)) + int(overview.get("unanswered_count", 0))) > 0
        has_staff = (
            bool(snap.get("exclusive", {}).get("departments"))
            or bool(snap.get("shared", {}).get("individual_contrib"))
            or bool(snap.get("unmatched_responders"))
        )

        timeout_module: Optional[Dict[str, Any]] = None
        if time_slot == MONTH_SLOT:
            # 月报清单：月区间 + day 槽（09:00-18:30）实时查询；清单非空才挂模块
            # （月报 KPI 的 has_timeout 统计 day+evening，与 day-only 清单口径不同，不作挂载依据）
            month_start = report_date.replace(day=1)
            month_events = await self.report_repo.list_all_timeout_conversations_range(
                month_start, report_date, ("day",)
            )
            if month_events:
                timeout_module = {
                    "items": [_timeout_event_dict(e) for e in month_events[:_MAX_TIMEOUT_ITEMS]],
                    "total": len(month_events),
                    "truncated": len(month_events) > _MAX_TIMEOUT_ITEMS,
                    "scope_note": "仅统计白天(09:00-18:30)时段",
                }
        elif has_timeout:
            events = await self.report_repo.list_all_timeout_conversations(report_date, time_slot)
            timeout_module = {
                "items": [_timeout_event_dict(e) for e in events[:_MAX_TIMEOUT_ITEMS]],
                "total": len(events),
                "truncated": len(events) > _MAX_TIMEOUT_ITEMS,
            }

        group_reply_items = await self.report_repo.get_group_reply_stats(report_date, time_slot)
        volume_items = await self.report_repo.aggregate_customer_volume(report_date, time_slot, DEFAULT_TOP_N)
        # 需求清单：空分组（LLM 关闭/降级产出空清单）按空模块省略
        requirement_json = report.requirement_analysis_json or None
        if requirement_json and not requirement_json.get("groups"):
            requirement_json = None
        # 诉求内容分析：按群负责人所属组别分组后内嵌（空结构按空模块省略；月报不含 LLM 栏目）
        demand_module: Optional[Dict[str, Any]] = None
        if time_slot != MONTH_SLOT:
            demand_payload = report.demand_analysis_json or {}
            if demand_payload.get("demands") or demand_payload.get("topics") or demand_payload.get("top_questions"):
                roomids = sorted(
                    {
                        str(d.get("roomid"))
                        for d in demand_payload.get("demands") or []
                        if isinstance(d, dict) and d.get("roomid")
                    }
                )
                room_dept = await map_roomid_to_owner_departments(self.db, roomids)
                dept_order = [d.name for d in await DepartmentRepository(self.db).list_active()]
                grouped = group_demands_by_owner_department(demand_payload, room_dept, dept_order)
                demand_module = grouped.model_dump()

        return {
            "report_date": report_date.isoformat(),
            "slot_label": SLOT_LABELS.get(time_slot, time_slot),
            "monthly": time_slot == MONTH_SLOT,
            "modules": {
                "overview": overview or None,
                "timeout": timeout_module,
                "staff": snap if (has_staff and snap) else None,
                "group_reply": group_reply_items or None,
                "behavior": report.behavior_analysis_json or None,
                "requirement": requirement_json,
                "demand": demand_module,
                "service": report.service_quality_json or None,
                "product": report.product_issues_json or None,
                "volume": volume_items or None,
                "minutes": report.minutes_json or None,
            },
        }

    async def create_or_reuse(self, report_date: str, time_slot: str) -> Tuple[str, bool]:
        """
        签发或复用分享链接：Redis 命中既有 token 且渲染版本一致时直接返回，否则（缓存缺失或渲染代码
        升级导致版本落后，先失效旧链接）从结构化数据渲染 HTML 上传 COS 并登记 file_record，
        返回渲染接口 URL（{REPORT_SHARE_PAGE_BASE_URL}/share/report/{token}）。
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
            detail = json.loads(cached) if cached else None
            if detail and detail.get("share_url") and detail.get("render_version") == _RENDER_VERSION:
                logger.info("报告分享复用既有 token: {} {}", report_date, time_slot)
                return detail["share_url"], True
            # 缓存详情缺失或渲染版本落后（渲染代码升级部署）：旧静态页展示可能与页面脱节，
            # 失效旧链接（清键 + 递减引用 + 物理清理）后走重新渲染
            logger.info(
                "报告分享缓存渲染版本不匹配，作废旧链接重新渲染: {} {} 缓存版本={} 当前版本={}",
                report_date,
                time_slot,
                (detail or {}).get("render_version"),
                _RENDER_VERSION,
            )
            await self.invalidate(report_date, time_slot)

        report = await self.report_repo.get_by_date_and_slot(date.fromisoformat(report_date), time_slot)
        if report is None or report.status != "succeeded":
            raise AppException(
                code=ErrorCode.NOT_FOUND,
                message=f"{report_date} {time_slot} 报告尚未生成成功，无法分享",
                status_code=404,
            )

        base_url = get_settings().REPORT_SHARE_PAGE_BASE_URL.rstrip("/")
        if not base_url:
            raise AppException(
                code=ErrorCode.INTERNAL_ERROR,
                message="分享链接签发失败：REPORT_SHARE_PAGE_BASE_URL 未配置",
                status_code=500,
            )

        context = await self._build_share_context(report)
        data = render_share_html(context).encode("utf-8")
        file_md5 = hashlib.md5(data).hexdigest()
        token = secrets.token_urlsafe(32)
        file_name = f"chat_analysis_{report_date}_{time_slot}_{token}.html"

        result = await get_cos_uploader().upload_bytes(
            data=data,
            module_name=_COS_MODULE,
            file_name=file_name,
            file_md5=file_md5,
            content_type="text/html; charset=utf-8",
        )
        cos_url = result.access_url
        cos_key = _extract_cos_key(cos_url)
        # 对外分享链接 = 免登录渲染接口（企微内直接渲染，不触发下载）
        share_url = f"{base_url}/share/report/{token}"

        file_record = await self.file_record_repo.insert(
            uploader="system",
            file_name=file_name,
            file_size_kb=max(1, (len(data) + 1023) // 1024),
            file_md5=file_md5,
            ref_count=1,
            file_key=cos_key,
            download_url=cos_url,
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
                "render_version": _RENDER_VERSION,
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
            logger.warning(
                "报告分享失效失败（忽略，由过期清理任务兜底）: {} {} err={}",
                report_date,
                time_slot,
                exc,
            )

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
        # 统一出口：接收人读控制中心「报告推送」配置（回落环境变量标签通道）；手动推送为显式动作，不受自动推送开关门控
        ok = await push_report_markdown(self.db, content, label="报告分享链接推送", ignore_enabled=True)
        if not ok:
            logger.warning("报告分享链接推送失败或跳过（链接已签发）: {} {}", report_date, time_slot)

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
    lines: List[str] = ["### 聊天记录分析报告", f"> 日期：{report_date}"]
    for slot, url in items.items():
        lines.append(f"[{SLOT_LABELS.get(slot, slot)}报告]({url})")
    return "\n".join(lines)


def build_monthly_push_content(share_url: str, year: int, month: int) -> str:
    """
    构造月报推送 markdown（每月 1 号月报任务用）。

    :param share_url: 已签发的月报分享链接
    :type share_url: str
    :param year: 月报年份
    :type year: int
    :param month: 月报月份
    :type month: int
    :return: 月报推送 markdown
    :rtype: str
    """
    return "\n".join(
        [
            "### 聊天记录分析月报",
            f"> 月份：{year:04d}-{month:02d}",
            f"[点击查看完整月报]({share_url})",
        ]
    )
