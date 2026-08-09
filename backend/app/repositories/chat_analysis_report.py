#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 Repository — 报告 CRUD + 事件批量写入 + 多维聚合查询（按 report_date + time_slot）

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.base import BaseRepository

# 时长分桶固定顺序
BUCKET_ORDER: Tuple[str, ...] = (
    "under_1",
    "1_5",
    "5_15",
    "15_30",
    "over_30",
    "unanswered",
)
DEFAULT_TOP_N = 10


class ChatAnalysisReportRepository(BaseRepository[ChatAnalysisReport]):
    """聊天分析报告数据访问层（报告头 + 事件流水）。所有读写按 (report_date, time_slot) 维度。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=ChatAnalysisReport, db=db)

    # ---------------- 报告头 ----------------

    async def get_by_date_and_slot(self, report_date: date, time_slot: str) -> Optional[ChatAnalysisReport]:
        """按 (日期, 时段) 获取有效报告。"""
        result = await self.db.execute(
            select(ChatAnalysisReport).where(
                ChatAnalysisReport.report_date == report_date,
                ChatAnalysisReport.time_slot == time_slot,
                ChatAnalysisReport.is_deleted == 0,
            )
        )
        return result.scalar_one_or_none()

    async def list_success_date_slots(self) -> List[Tuple[date, str]]:
        """返回含成功报告的 (日期, 时段) 列表，按日期倒序、时段正序。"""
        result = await self.db.execute(
            select(ChatAnalysisReport.report_date, ChatAnalysisReport.time_slot)
            .where(
                ChatAnalysisReport.is_deleted == 0,
                ChatAnalysisReport.status == "succeeded",
            )
            .order_by(
                ChatAnalysisReport.report_date.desc(),
                ChatAnalysisReport.time_slot.asc(),
            )
        )
        return [(row[0], row[1]) for row in result.all()]

    async def list_succeeded_by_date(self, report_date: date) -> List[ChatAnalysisReport]:
        """返回某日全部时段的成功报告（用于推送等场景）。"""
        result = await self.db.execute(
            select(ChatAnalysisReport)
            .where(
                ChatAnalysisReport.report_date == report_date,
                ChatAnalysisReport.status == "succeeded",
                ChatAnalysisReport.is_deleted == 0,
            )
            .order_by(ChatAnalysisReport.time_slot.asc())
        )
        return list(result.scalars().all())

    async def reclaim_stale_generating(self, before: datetime) -> int:
        """将长期生成中的报告标记为 stale。"""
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

    async def clear_by_date(self, report_date: date) -> int:
        """
        硬删除某日全部时段的报告 + 事件（用于"先清后跑"模式，强制重生成）。
        :param report_date: 报告日期
        :return: 删除的报告条数
        :rtype: int
        """
        await self.db.execute(delete(ChatAnalysisReplyEvent).where(ChatAnalysisReplyEvent.report_date == report_date))
        result = await self.db.execute(delete(ChatAnalysisReport).where(ChatAnalysisReport.report_date == report_date))
        await self.db.flush()
        return int(result.rowcount or 0)

    # ---------------- 事件流水 ----------------

    async def replace_events(self, report_date: date, time_slot: str, events: List[ChatAnalysisReplyEvent]) -> None:
        """清空同 (report_date, time_slot) 旧事件并批量写入新事件。"""
        await self.db.execute(
            delete(ChatAnalysisReplyEvent).where(
                ChatAnalysisReplyEvent.report_date == report_date,
                ChatAnalysisReplyEvent.time_slot == time_slot,
            )
        )
        if events:
            self.db.add_all(events)
            await self.db.flush()

    def _slot_conds(self, report_date: date, time_slot: str) -> List[Any]:
        """返回事件表 (report_date + time_slot + 未删除) 的通用条件。"""
        return [
            ChatAnalysisReplyEvent.report_date == report_date,
            ChatAnalysisReplyEvent.time_slot == time_slot,
            ChatAnalysisReplyEvent.is_deleted == 0,
        ]

    # ---------------- 聚合查询 ----------------

    async def aggregate_overview(self, report_date: date, time_slot: str) -> Dict[str, Any]:
        """聚合一览图 KPI。"""
        base = self._slot_conds(report_date, time_slot)
        total_turns = (
            await self.db.execute(select(func.count()).select_from(ChatAnalysisReplyEvent).where(*base))
        ).scalar() or 0
        answered_avg = (
            await self.db.execute(
                select(func.avg(ChatAnalysisReplyEvent.reply_duration_seconds)).where(
                    *base,
                    ChatAnalysisReplyEvent.reply_duration_seconds.is_not(None),
                )
            )
        ).scalar()
        unanswered_count = (
            await self.db.execute(
                select(func.count())
                .select_from(ChatAnalysisReplyEvent)
                .where(*base, ChatAnalysisReplyEvent.bucket == "unanswered")
            )
        ).scalar() or 0
        customer_count = (
            await self.db.execute(
                select(func.count(func.distinct(ChatAnalysisReplyEvent.customer_wx_user_id))).where(*base)
            )
        ).scalar() or 0
        staff_count = (
            await self.db.execute(
                select(func.count(func.distinct(ChatAnalysisReplyEvent.staff_id))).where(
                    *base,
                    ChatAnalysisReplyEvent.staff_id.is_not(None),
                )
            )
        ).scalar() or 0
        bucket_rows = (
            await self.db.execute(
                select(ChatAnalysisReplyEvent.bucket, func.count()).where(*base).group_by(ChatAnalysisReplyEvent.bucket)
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

    async def aggregate_staff_timeliness(self, report_date: date, time_slot: str) -> Dict[str, Any]:
        """聚合员工时效及未归属事件的覆盖摘要。"""
        base = self._slot_conds(report_date, time_slot)
        assigned_condition = ChatAnalysisReplyEvent.staff_id.is_not(None)
        unmatched_condition = and_(
            ChatAnalysisReplyEvent.staff_id.is_(None),
            ChatAnalysisReplyEvent.responder_type == 2,
        )
        bot_condition = and_(
            ChatAnalysisReplyEvent.staff_id.is_(None),
            ChatAnalysisReplyEvent.responder_type == 1,
        )
        coverage_row = (
            await self.db.execute(
                select(
                    func.count(),
                    func.count(case((assigned_condition, 1))),
                    func.count(case((unmatched_condition, 1))),
                    func.count(case((bot_condition, 1))),
                    func.count(
                        case(
                            (
                                and_(
                                    ChatAnalysisReplyEvent.staff_id.is_(None),
                                    ChatAnalysisReplyEvent.responder_type.is_(None),
                                ),
                                1,
                            )
                        )
                    ),
                ).where(*base)
            )
        ).one()
        coverage = {
            "total_event_count": int(coverage_row[0]),
            "assigned_staff_event_count": int(coverage_row[1]),
            "unmatched_staff_event_count": int(coverage_row[2]),
            "bot_event_count": int(coverage_row[3]),
            "unanswered_event_count": int(coverage_row[4]),
        }
        rows = (
            await self.db.execute(
                select(
                    ChatAnalysisReplyEvent.staff_id,
                    ChatAnalysisReplyEvent.staff_name,
                    ChatAnalysisReplyEvent.department_id,
                    ChatAnalysisReplyEvent.responder_wx_user_id,
                    ChatAnalysisReplyEvent.bucket,
                    func.count(),
                )
                .where(
                    *base,
                    assigned_condition | (ChatAnalysisReplyEvent.responder_type == 2),
                )
                .group_by(
                    ChatAnalysisReplyEvent.staff_id,
                    ChatAnalysisReplyEvent.staff_name,
                    ChatAnalysisReplyEvent.department_id,
                    ChatAnalysisReplyEvent.responder_wx_user_id,
                    ChatAnalysisReplyEvent.bucket,
                )
            )
        ).all()
        assigned: Dict[Tuple[int, Optional[int]], Dict[str, Any]] = {}
        unmatched: Dict[Optional[str], Dict[str, Any]] = {}
        for (
            staff_id,
            staff_name,
            department_id,
            responder_wx_user_id,
            bucket,
            count,
        ) in rows:
            if staff_id is not None:
                entry = assigned.setdefault(
                    (staff_id, department_id),
                    {
                        "staff_id": staff_id,
                        "staff_name": staff_name,
                        "department_id": department_id,
                        "responder_wx_user_id": responder_wx_user_id,
                        "buckets": {name: 0 for name in BUCKET_ORDER},
                        "reply_count": 0,
                    },
                )
            else:
                entry = unmatched.setdefault(
                    responder_wx_user_id,
                    {
                        "staff_id": None,
                        "staff_name": None,
                        "responder_wx_user_id": responder_wx_user_id,
                        "buckets": {name: 0 for name in BUCKET_ORDER},
                        "reply_count": 0,
                    },
                )
            entry["buckets"][bucket] = int(count)
        # reply_count = 5 个已回复分桶之和（不含 unanswered）
        for entry in list(assigned.values()) + list(unmatched.values()):
            buckets = entry["buckets"]
            entry["reply_count"] = int(
                buckets["under_1"] + buckets["1_5"] + buckets["5_15"] + buckets["15_30"] + buckets["over_30"]
            )
        return {
            "coverage": coverage,
            "staffs": list(assigned.values()),
            "unmatched_responders": list(unmatched.values()),
        }

    async def aggregate_customer_volume(
        self, report_date: date, time_slot: str, top_n: int = DEFAULT_TOP_N
    ) -> List[Dict[str, Any]]:
        """聚合客户咨询量 TOP N。"""
        rows = (
            await self.db.execute(
                select(
                    ChatAnalysisReplyEvent.customer_wx_user_id,
                    ChatAnalysisReplyEvent.customer_name,
                    func.count(),
                )
                .where(*self._slot_conds(report_date, time_slot))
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
        time_slot: str,
        bucket_filter: Optional[List[str]] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[ChatAnalysisReplyEvent], int]:
        """列出超 15 分钟会话事件，支持分页与桶过滤。"""
        buckets = bucket_filter or ["15_30", "over_30", "unanswered"]
        conditions = [
            *self._slot_conds(report_date, time_slot),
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

    async def list_all_timeout_conversations(
        self,
        report_date: date,
        time_slot: str,
        bucket_filter: Optional[List[str]] = None,
    ) -> List[ChatAnalysisReplyEvent]:
        """列出超 15 分钟会话事件全量（不分页，供 Excel 导出）。"""
        buckets = bucket_filter or ["15_30", "over_30", "unanswered"]
        conditions = [
            *self._slot_conds(report_date, time_slot),
            ChatAnalysisReplyEvent.bucket.in_(buckets),
        ]
        result = await self.db.execute(
            select(ChatAnalysisReplyEvent)
            .where(*conditions)
            .order_by(
                ChatAnalysisReplyEvent.reply_duration_seconds.desc().nulls_last(),
                ChatAnalysisReplyEvent.id.asc(),
            )
        )
        return list(result.scalars().all())
