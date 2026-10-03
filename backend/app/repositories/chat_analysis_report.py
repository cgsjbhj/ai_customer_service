#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 Repository — 报告 CRUD + 事件批量写入 + 时长口径聚合（按 report_date + time_slot）

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_analysis_report import ChatAnalysisReplyEvent, ChatAnalysisReport
from app.repositories.base import BaseRepository

# 时长分桶固定顺序（一览图 KPI 分桶分布 + 员工时效细分的粗分桶口径）
BUCKET_ORDER: Tuple[str, ...] = (
    "under_1",
    "1_5",
    "5_15",
    "15_30",
    "over_30",
    "unanswered",
)
DEFAULT_TOP_N = 10
# 月报存储槽（time_slot 值）：整月一整份报告，不参与 TIME_SLOTS 配对窗口
MONTH_SLOT = "month"
# 月报聚合纳入的日报时段（与日报生成口径一致，night 不并入）
MONTH_REPORT_SLOTS: Tuple[str, ...] = ("day", "evening")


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
        """
        返回含成功报告的 (日期, 时段) 列表，按日期倒序、时段正序。

        排除 month 槽（月报）：报告页时段下拉仅覆盖日报 day/evening/night，
        月报行（report_date=月末）混入会导致仅含月报的日期时段下拉为空、
        且按 day 请求该日期返回 404；月报经分享链接查看。
        """
        result = await self.db.execute(
            select(ChatAnalysisReport.report_date, ChatAnalysisReport.time_slot)
            .where(
                ChatAnalysisReport.is_deleted == 0,
                ChatAnalysisReport.status == "succeeded",
                ChatAnalysisReport.time_slot != MONTH_SLOT,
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

    async def list_success_month_reports(self) -> List[date]:
        """
        返回全部成功月报的报告日期（= 上月最后一天），按日期倒序。

        供报告页月报 Tab 构建可选月份列表；仅含 month 槽的成功行。

        :return: 月末日期列表（倒序）
        :rtype: List[date]
        """
        result = await self.db.execute(
            select(ChatAnalysisReport.report_date)
            .where(
                ChatAnalysisReport.is_deleted == 0,
                ChatAnalysisReport.status == "succeeded",
                ChatAnalysisReport.time_slot == MONTH_SLOT,
            )
            .order_by(ChatAnalysisReport.report_date.desc())
        )
        return [row[0] for row in result.all()]

    async def get_group_reply_stats(self, report_date: date, time_slot: str) -> List[Dict[str, Any]]:
        """
        读取员工群回复统计（全群口径，不区分绑定关系）。报告不存在或无数据返回空列表。

        :param report_date: 报告日期
        :type report_date: date
        :param time_slot: 时段 day/evening/night
        :type time_slot: str
        :return: 统计项列表（responder_wx_user_id/staff_name/replied_room_count/message_count）
        :rtype: List[Dict[str, Any]]
        """
        report = await self.get_by_date_and_slot(report_date, time_slot)
        if report is None or not report.group_reply_stats_json:
            return []
        return list(report.group_reply_stats_json.get("items") or [])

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
        排除 month 槽：月报（report_date=月末）不得被日报清空重生成连带删除。
        :param report_date: 报告日期
        :return: 删除的报告条数
        :rtype: int
        """
        await self.db.execute(
            delete(ChatAnalysisReplyEvent).where(
                ChatAnalysisReplyEvent.report_date == report_date,
                ChatAnalysisReplyEvent.time_slot != MONTH_SLOT,
            )
        )
        result = await self.db.execute(
            delete(ChatAnalysisReport).where(
                ChatAnalysisReport.report_date == report_date,
                ChatAnalysisReport.time_slot != MONTH_SLOT,
            )
        )
        await self.db.flush()
        return int(result.rowcount or 0)

    async def delete_month_report(self, report_date: date) -> int:
        """
        定向删除某日的月报行（time_slot=month，月报幂等重建用）；不触碰同日日报槽。

        :param report_date: 月报的报告日期（上月最后一天）
        :type report_date: date
        :return: 删除的报告条数
        :rtype: int
        """
        result = await self.db.execute(
            delete(ChatAnalysisReport).where(
                ChatAnalysisReport.report_date == report_date,
                ChatAnalysisReport.time_slot == MONTH_SLOT,
            )
        )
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

    @staticmethod
    def _range_conds(start_date: date, end_date: date, slots: Tuple[str, ...]) -> List[Any]:
        """返回事件表 (report_date 区间 + time_slot 集合 + 未删除) 的通用条件（月度聚合用）。"""
        return [
            ChatAnalysisReplyEvent.report_date >= start_date,
            ChatAnalysisReplyEvent.report_date <= end_date,
            ChatAnalysisReplyEvent.time_slot.in_(slots),
            ChatAnalysisReplyEvent.is_deleted == 0,
        ]

    # ---------------- 聚合查询 ----------------

    async def aggregate_overview(self, report_date: date, time_slot: str) -> Dict[str, Any]:
        """
        聚合一览图 KPI（纯时长口径 + 回复时长分桶分布）。

        :return: 总回合数 / 平均等待秒 / 已回复数 / 超时数 / 超时率 / 未回复数 / 客户数 / 员工数 / buckets 分桶计数
        :rtype: Dict[str, Any]
        """
        return await self._aggregate_overview(self._slot_conds(report_date, time_slot))

    async def aggregate_overview_range(
        self,
        start_date: date,
        end_date: date,
        slots: Tuple[str, ...] = MONTH_REPORT_SLOTS,
    ) -> Dict[str, Any]:
        """
        聚合日期区间内多个时段的一览图 KPI（月报口径：等价于各日报槽位数字求和）。

        :param start_date: 起始日期（含）
        :type start_date: date
        :param end_date: 结束日期（含）
        :type end_date: date
        :param slots: 纳入的时段集合，默认日报生成的 day+evening
        :type slots: Tuple[str, ...]
        :return: 同 aggregate_overview 结构
        :rtype: Dict[str, Any]
        """
        return await self._aggregate_overview(self._range_conds(start_date, end_date, slots))

    async def _aggregate_overview(self, base: List[Any]) -> Dict[str, Any]:
        """
        按给定条件聚合一览图 KPI（单槽 / 月度区间共用实现）。

        :param base: 事件表通用过滤条件
        :type base: List[Any]
        :return: 总回合数 / 平均等待秒 / 已回复数 / 超时数 / 超时率 / 未回复数 / 客户数 / 员工数 / buckets 分桶计数
        :rtype: Dict[str, Any]
        """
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
        answered_count = (
            await self.db.execute(
                select(func.count()).where(
                    *base,
                    ChatAnalysisReplyEvent.reply_duration_seconds.is_not(None),
                )
            )
        ).scalar() or 0
        timeout_count = (
            await self.db.execute(
                select(func.count()).where(
                    *base,
                    ChatAnalysisReplyEvent.is_timeout.is_(True),
                )
            )
        ).scalar() or 0
        unanswered_count = (
            await self.db.execute(
                select(func.count()).where(
                    *base,
                    ChatAnalysisReplyEvent.reply_msgid.is_(None),
                )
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
        bucket_counts = dict.fromkeys(BUCKET_ORDER, 0)
        for name, cnt in bucket_rows:
            bucket_counts[name] = int(cnt)
        return {
            "buckets": bucket_counts,
            "total_turns": int(total_turns),
            "avg_reply_seconds": (round(float(answered_avg), 1) if answered_avg is not None else 0),
            "answered_count": int(answered_count),
            "timeout_count": int(timeout_count),
            "timeout_rate": (round(timeout_count / answered_count, 4) if answered_count else 0.0),
            "unanswered_count": int(unanswered_count),
            "customer_count": int(customer_count),
            "staff_count": int(staff_count),
        }

    async def list_slot_events(self, report_date: date, time_slot: str) -> List[ChatAnalysisReplyEvent]:
        """返回某时段全部回复事件（供归责策略聚合，service 层投影为 AttributionEvent）。"""
        result = await self.db.execute(select(ChatAnalysisReplyEvent).where(*self._slot_conds(report_date, time_slot)))
        return list(result.scalars().all())

    async def list_month_events(
        self,
        start_date: date,
        end_date: date,
        slots: Tuple[str, ...] = MONTH_REPORT_SLOTS,
    ) -> List[ChatAnalysisReplyEvent]:
        """
        返回日期区间内多个时段的全部回复事件（月报聚合用，等价于各日报事件并集）。

        :param start_date: 起始日期（含）
        :type start_date: date
        :param end_date: 结束日期（含）
        :type end_date: date
        :param slots: 纳入的时段集合，默认日报生成的 day+evening
        :type slots: Tuple[str, ...]
        :return: 事件列表
        :rtype: List[ChatAnalysisReplyEvent]
        """
        result = await self.db.execute(
            select(ChatAnalysisReplyEvent).where(*self._range_conds(start_date, end_date, slots))
        )
        return list(result.scalars().all())

    async def aggregate_customer_volume(
        self, report_date: date, time_slot: str, top_n: int = DEFAULT_TOP_N
    ) -> List[Dict[str, Any]]:
        """聚合客户咨询量 TOP N。"""
        return await self._aggregate_customer_volume(self._slot_conds(report_date, time_slot), top_n)

    async def aggregate_customer_volume_range(
        self,
        start_date: date,
        end_date: date,
        top_n: int = DEFAULT_TOP_N,
        slots: Tuple[str, ...] = MONTH_REPORT_SLOTS,
    ) -> List[Dict[str, Any]]:
        """
        聚合日期区间内多个时段的客户咨询量 TOP N（月报口径）。

        :param start_date: 起始日期（含）
        :type start_date: date
        :param end_date: 结束日期（含）
        :type end_date: date
        :param top_n: TOP N
        :type top_n: int
        :param slots: 纳入的时段集合，默认日报生成的 day+evening
        :type slots: Tuple[str, ...]
        :return: 客户咨询量条目列表
        :rtype: List[Dict[str, Any]]
        """
        return await self._aggregate_customer_volume(self._range_conds(start_date, end_date, slots), top_n)

    async def _aggregate_customer_volume(self, base: List[Any], top_n: int) -> List[Dict[str, Any]]:
        """
        按给定条件聚合客户咨询量 TOP N（单槽 / 月度区间共用实现）。

        :param base: 事件表通用过滤条件
        :type base: List[Any]
        :param top_n: TOP N
        :type top_n: int
        :return: 客户咨询量条目列表
        :rtype: List[Dict[str, Any]]
        """
        rows = (
            await self.db.execute(
                select(
                    ChatAnalysisReplyEvent.customer_wx_user_id,
                    ChatAnalysisReplyEvent.customer_name,
                    func.count(),
                )
                .where(*base)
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
        page: int = 1,
        page_size: int = 20,
        keyword: Optional[str] = None,
        responder: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Tuple[List[ChatAnalysisReplyEvent], int]:
        """
        列出超时（``is_timeout``）或未回复的会话事件，支持筛选与分页。

        :param report_date: 报告日期
        :param time_slot: 时段
        :param page: 页码（1 起）
        :param page_size: 每页条数
        :param keyword: 关键字（客户名/群名/问题内容模糊匹配）
        :param responder: 回复人（员工名，精确匹配）
        :param status: 状态筛选（timeout=仅超时 / unanswered=仅未回复，缺省全部）
        :return: (事件列表, 总数)
        :rtype: Tuple[List[ChatAnalysisReplyEvent], int]
        """
        conditions = self._filter_conds(
            self._timeout_conds(self._slot_conds(report_date, time_slot)),
            keyword=keyword,
            responder=responder,
            status=status,
        )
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
        keyword: Optional[str] = None,
        responder: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[ChatAnalysisReplyEvent]:
        """
        列出超时或未回复会话事件全量（不分页，供 Excel 导出；支持筛选）。

        :param report_date: 报告日期
        :param time_slot: 时段
        :param keyword: 关键字（客户名/群名/问题内容模糊匹配）
        :param responder: 回复人（员工名，精确匹配）
        :param status: 状态筛选（timeout/unanswered）
        :return: 事件列表（等待时长降序，未回复排最后）
        :rtype: List[ChatAnalysisReplyEvent]
        """
        conditions = self._filter_conds(
            self._timeout_conds(self._slot_conds(report_date, time_slot)),
            keyword=keyword,
            responder=responder,
            status=status,
        )
        result = await self.db.execute(
            select(ChatAnalysisReplyEvent)
            .where(*conditions)
            .order_by(
                ChatAnalysisReplyEvent.reply_duration_seconds.desc().nulls_last(),
                ChatAnalysisReplyEvent.id.asc(),
            )
        )
        return list(result.scalars().all())

    @staticmethod
    def _filter_conds(
        base: List[Any],
        keyword: Optional[str] = None,
        responder: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[Any]:
        """
        在超时清单口径上叠加高级筛选（查询接口与导出共用，保证「所见即所得」）。

        :param base: 基础条件列表（含超时口径）
        :param keyword: 关键字（客户名/群名/问题内容 ilike 模糊）
        :param responder: 回复人（员工名精确匹配）
        :param status: 状态筛选（timeout=仅超时 / unanswered=仅未回复）
        :return: 叠加筛选后的条件列表
        :rtype: List[Any]
        """
        conditions = list(base)
        if keyword:
            like = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    ChatAnalysisReplyEvent.room_name.ilike(like),
                    ChatAnalysisReplyEvent.customer_name.ilike(like),
                    ChatAnalysisReplyEvent.question_content.ilike(like),
                )
            )
        if responder:
            conditions.append(ChatAnalysisReplyEvent.staff_name == responder.strip())
        if status == "timeout":
            conditions.append(ChatAnalysisReplyEvent.is_timeout.is_(True))
        elif status == "unanswered":
            conditions.append(ChatAnalysisReplyEvent.reply_msgid.is_(None))
        return conditions

    @staticmethod
    def _timeout_conds(base: List[Any]) -> List[Any]:
        """在通用条件上叠加超时清单口径：is_timeout 或未回复（纯时长单一口径）。"""
        return [
            *base,
            or_(
                ChatAnalysisReplyEvent.is_timeout.is_(True),
                ChatAnalysisReplyEvent.reply_msgid.is_(None),
            ),
        ]

    async def list_timeout_conversations_range(
        self,
        start_date: date,
        end_date: date,
        slots: Tuple[str, ...],
        page: int = 1,
        page_size: int = 20,
        keyword: Optional[str] = None,
        responder: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Tuple[List[ChatAnalysisReplyEvent], int]:
        """
        列出日期区间内指定时段集合的超时或未回复会话事件，支持筛选与分页（月报清单口径）。

        过滤与排序规则与单日 ``list_timeout_conversations`` 完全一致，
        仅日期维度从单日扩展为区间。

        :param start_date: 起始日期（含）
        :type start_date: date
        :param end_date: 结束日期（含）
        :type end_date: date
        :param slots: 纳入的时段集合（月报取 ``("day",)``）
        :type slots: Tuple[str, ...]
        :param page: 页码（1 起）
        :type page: int
        :param page_size: 每页条数
        :type page_size: int
        :param keyword: 关键字（客户名/群名/问题内容模糊匹配）
        :type keyword: Optional[str]
        :param responder: 回复人（员工名，精确匹配）
        :type responder: Optional[str]
        :param status: 状态筛选（timeout/unanswered）
        :type status: Optional[str]
        :return: (事件列表, 总数)
        :rtype: Tuple[List[ChatAnalysisReplyEvent], int]
        """
        conditions = self._filter_conds(
            self._timeout_conds(self._range_conds(start_date, end_date, slots)),
            keyword=keyword,
            responder=responder,
            status=status,
        )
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

    async def list_all_timeout_conversations_range(
        self,
        start_date: date,
        end_date: date,
        slots: Tuple[str, ...],
        keyword: Optional[str] = None,
        responder: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[ChatAnalysisReplyEvent]:
        """
        列出日期区间内指定时段集合的超时或未回复会话事件全量（不分页，供月度导出/分享页；支持筛选）。

        :param start_date: 起始日期（含）
        :type start_date: date
        :param end_date: 结束日期（含）
        :type end_date: date
        :param slots: 纳入的时段集合（月报取 ``("day",)``）
        :type slots: Tuple[str, ...]
        :param keyword: 关键字（客户名/群名/问题内容模糊匹配）
        :type keyword: Optional[str]
        :param responder: 回复人（员工名，精确匹配）
        :type responder: Optional[str]
        :param status: 状态筛选（timeout/unanswered）
        :type status: Optional[str]
        :return: 事件列表（等待时长降序，未回复排最后）
        :rtype: List[ChatAnalysisReplyEvent]
        """
        conditions = self._filter_conds(
            self._timeout_conds(self._range_conds(start_date, end_date, slots)),
            keyword=keyword,
            responder=responder,
            status=status,
        )
        result = await self.db.execute(
            select(ChatAnalysisReplyEvent)
            .where(*conditions)
            .order_by(
                ChatAnalysisReplyEvent.reply_duration_seconds.desc().nulls_last(),
                ChatAnalysisReplyEvent.id.asc(),
            )
        )
        return list(result.scalars().all())
