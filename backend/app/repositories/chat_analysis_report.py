#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 聊天分析报告 Repository — 报告 CRUD + 事件批量写入 + 多维聚合查询

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.base import BaseRepository

# 时长分桶固定顺序（用于 KPI 占位）
BUCKET_ORDER: Tuple[str, ...] = (
    "under_1",
    "1_5",
    "5_15",
    "15_30",
    "over_30",
    "unanswered",
)
# 默认客户咨询量 TOP N
DEFAULT_TOP_N = 10


class ChatAnalysisReportRepository(BaseRepository[ChatAnalysisReport]):
    """聊天分析报告数据访问层（报告头 + 事件流水）。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=ChatAnalysisReport, db=db)

    # ---------------- 报告头 ----------------

    async def get_by_date(self, report_date: date) -> Optional[ChatAnalysisReport]:
        """
        按日期获取有效报告。
        :param report_date: 报告日期
        :return: 报告或 None
        :rtype: Optional[ChatAnalysisReport]
        """
        result = await self.db.execute(
            select(ChatAnalysisReport).where(
                ChatAnalysisReport.report_date == report_date,
                ChatAnalysisReport.is_deleted == 0,
            )
        )
        return result.scalar_one_or_none()

    async def list_success_dates(self) -> List[date]:
        """查询含成功报告的日期，按倒序返回。"""
        result = await self.db.execute(
            select(ChatAnalysisReport.report_date)
            .where(
                ChatAnalysisReport.is_deleted == 0,
                ChatAnalysisReport.status == "succeeded",
            )
            .distinct()
            .order_by(ChatAnalysisReport.report_date.desc())
        )
        return [row[0] for row in result.all()]

    async def reclaim_stale_generating(self, before: datetime) -> int:
        """
        将长期生成中的报告标记为 stale，供后续重新领取。
        :param before: 更新时间早于此的 generating 视为僵死
        :return: 回收条数
        :rtype: int
        """
        result = await self.db.execute(
            select(ChatAnalysisReport).where(
                ChatAnalysisReport.status == "generating",
                ChatAnalysisReport.updated_at < before,
                ChatAnalysisReport.is_deleted == 0,
            )
        )
        records = list(result.scalars().all())
        for record in records:
            record.status = "stale"
        await self.db.flush()
        return len(records)

    # ---------------- 事件流水 ----------------

    async def replace_events(self, report_date: date, events: List[ChatAnalysisReplyEvent]) -> None:
        """
        清空同 report_date 旧事件并批量写入新事件。
        :param report_date: 报告日期
        :param events: 事件列表（未持久化实例）
        :return: None
        :rtype: None
        """
        await self.db.execute(delete(ChatAnalysisReplyEvent).where(ChatAnalysisReplyEvent.report_date == report_date))
        if events:
            self.db.add_all(events)
            await self.db.flush()

    # ---------------- 聚合查询 ----------------

    async def aggregate_overview(self, report_date: date) -> Dict[str, Any]:
        """
        聚合一览图 KPI：回合数、平均回复时长、未回复数、客户数、活跃员工数、各分桶计数。
        :return: 一览图 KPI 字典
        :rtype: Dict[str, Any]
        """
        total_turns = (
            await self.db.execute(
                select(func.count())
                .select_from(ChatAnalysisReplyEvent)
                .where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                )
            )
        ).scalar() or 0
        answered_avg = (
            await self.db.execute(
                select(func.avg(ChatAnalysisReplyEvent.reply_duration_seconds)).where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                    ChatAnalysisReplyEvent.reply_duration_seconds.is_not(None),
                )
            )
        ).scalar()
        unanswered_count = (
            await self.db.execute(
                select(func.count())
                .select_from(ChatAnalysisReplyEvent)
                .where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                    ChatAnalysisReplyEvent.bucket == "unanswered",
                )
            )
        ).scalar() or 0
        customer_count = (
            await self.db.execute(
                select(func.count(func.distinct(ChatAnalysisReplyEvent.customer_wx_user_id))).where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                )
            )
        ).scalar() or 0
        staff_count = (
            await self.db.execute(
                select(func.count(func.distinct(ChatAnalysisReplyEvent.staff_id))).where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                    ChatAnalysisReplyEvent.staff_id.is_not(None),
                )
            )
        ).scalar() or 0
        bucket_rows = (
            await self.db.execute(
                select(ChatAnalysisReplyEvent.bucket, func.count())
                .where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                )
                .group_by(ChatAnalysisReplyEvent.bucket)
            )
        ).all()
        bucket_counts = {name: 0 for name in BUCKET_ORDER}
        for name, cnt in bucket_rows:
            bucket_counts[name] = int(cnt)
        return {
            "total_turns": int(total_turns),
            "avg_reply_seconds": (round(float(answered_avg), 1) if answered_avg is not None else 0),
            "unanswered_count": int(unanswered_count),
            "customer_count": int(customer_count),
            "staff_count": int(staff_count),
            "buckets": bucket_counts,
        }

    async def aggregate_staff_timeliness(self, report_date: date) -> List[Dict[str, Any]]:
        """
        聚合员工时效分布，按 department_id、staff_id 分组，返回每个员工的各分桶计数。
        :return: 员工时效列表
        :rtype: List[Dict[str, Any]]
        """
        rows = (
            await self.db.execute(
                select(
                    ChatAnalysisReplyEvent.staff_id,
                    ChatAnalysisReplyEvent.staff_name,
                    ChatAnalysisReplyEvent.department_id,
                    ChatAnalysisReplyEvent.bucket,
                    func.count(),
                )
                .where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                    ChatAnalysisReplyEvent.staff_id.is_not(None),
                )
                .group_by(
                    ChatAnalysisReplyEvent.staff_id,
                    ChatAnalysisReplyEvent.staff_name,
                    ChatAnalysisReplyEvent.department_id,
                    ChatAnalysisReplyEvent.bucket,
                )
            )
        ).all()
        grouped: Dict[Tuple[Optional[int], Optional[int]], Dict[str, Any]] = {}
        for staff_id, staff_name, department_id, bucket, cnt in rows:
            key = (staff_id, department_id)
            entry = grouped.setdefault(
                key,
                {
                    "staff_id": staff_id,
                    "staff_name": staff_name,
                    "department_id": department_id,
                    "buckets": {name: 0 for name in BUCKET_ORDER},
                },
            )
            entry["buckets"][bucket] = int(cnt)
        return list(grouped.values())

    async def aggregate_customer_volume(self, report_date: date, top_n: int = DEFAULT_TOP_N) -> List[Dict[str, Any]]:
        """
        聚合客户咨询量 TOP N。
        :return: 客户咨询量列表
        :rtype: List[Dict[str, Any]]
        """
        rows = (
            await self.db.execute(
                select(
                    ChatAnalysisReplyEvent.customer_wx_user_id,
                    ChatAnalysisReplyEvent.customer_name,
                    func.count(),
                )
                .where(
                    ChatAnalysisReplyEvent.report_date == report_date,
                    ChatAnalysisReplyEvent.is_deleted == 0,
                )
                .group_by(
                    ChatAnalysisReplyEvent.customer_wx_user_id,
                    ChatAnalysisReplyEvent.customer_name,
                )
                .order_by(func.count().desc())
                .limit(top_n)
            )
        ).all()
        return [{"customer_wx_user_id": uid, "customer_name": name, "turn_count": int(cnt)} for uid, name, cnt in rows]

    async def list_timeout_conversations(
        self,
        report_date: date,
        bucket_filter: Optional[List[str]] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[ChatAnalysisReplyEvent], int]:
        """
        列出超 15 分钟（含 15_30/over_30/unanswered）的回合事件，支持分页与桶过滤。
        :return: (事件列表, 总数)
        :rtype: Tuple[List[ChatAnalysisReplyEvent], int]
        """
        buckets = bucket_filter or ["15_30", "over_30", "unanswered"]
        conditions = [
            ChatAnalysisReplyEvent.report_date == report_date,
            ChatAnalysisReplyEvent.is_deleted == 0,
            ChatAnalysisReplyEvent.bucket.in_(buckets),
        ]
        total = (
            await self.db.execute(select(func.count()).select_from(ChatAnalysisReplyEvent).where(*conditions))
        ).scalar() or 0
        result = await self.db.execute(
            select(ChatAnalysisReplyEvent)
            .where(*conditions)
            .order_by(
                ChatAnalysisReplyEvent.reply_duration_seconds.desc().nulls_last(),
                ChatAnalysisReplyEvent.id.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total)
