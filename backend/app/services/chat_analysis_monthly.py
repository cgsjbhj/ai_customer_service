#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_monthly.py
# @Author: Wsl
# @Date: 2026/8/31
# @Desc: 聊天分析月报聚合服务 — 上月各日报事件并集聚合 + 消息量逐日逐槽重放，纯统计不调用大模型

import hashlib
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from typing import Any, Dict, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.chat_analysis_report import ChatAnalysisReport
from app.repositories.chat_analysis_report import (
    MONTH_REPORT_SLOTS,
    MONTH_SLOT,
    ChatAnalysisReportRepository,
)
from app.repositories.chat_record import ChatRecordRepository
from app.services.attribution_strategy import AttributionEvent
from app.services.chat_analysis_report import ChatAnalysisReportService
from app.services.room_service import map_roomid_to_bound_responders
from utils.logger_setup import logger

CST = timezone(timedelta(hours=8))


def _month_end(month_start: date) -> date:
    """
    返回某月最后一天。

    :param month_start: 月首日
    :type month_start: date
    :return: 该月最后一天
    :rtype: date
    """
    if month_start.month == 12:
        nxt = date(month_start.year + 1, 1, 1)
    else:
        nxt = date(month_start.year, month_start.month + 1, 1)
    return nxt - timedelta(days=1)


def _month_days(month_start: date) -> List[date]:
    """
    返回某月全部日期列表。

    :param month_start: 月首日
    :type month_start: date
    :return: 日期列表（首日至末日）
    :rtype: List[date]
    """
    days: List[date] = []
    cursor = month_start
    end = _month_end(month_start)
    while cursor <= end:
        days.append(cursor)
        cursor += timedelta(days=1)
    return days


class ChatAnalysisMonthlyService:
    """聊天分析月报编排：整月一整份、不分时段、仅纯统计栏目（无 LLM），口径与日报对应。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ChatAnalysisReportRepository(db)
        self.report_service = ChatAnalysisReportService(db)

    async def process_month(self, month_start: date, clear_existing: bool = True) -> str:
        """
        生成某个自然月的月报（time_slot=month、report_date=该月最后一天）。

        数据来源：该月各日报已落库配对事件（day+evening 槽）并集 + 该月原始群日记录。
        消息量按「日 × 槽」重放日报计数口径后求和；聚合完成后与日报存量统计核对并告警差异。
        仅触碰 month 槽，绝不删除该月日报。

        :param month_start: 目标月份首日
        :type month_start: date
        :param clear_existing: True 时先定向删除既有月报行再重建（清除已有记录，定时任务口径）；
            False 时复用既有月报行（无则新建，幂等模式）
        :type clear_existing: bool
        :return: succeeded / failed
        :rtype: str
        """
        started_at = monotonic()
        month_end = _month_end(month_start)
        month_days = _month_days(month_start)
        scan_start = datetime(month_start.year, month_start.month, month_start.day, tzinfo=CST)
        scan_end = datetime(month_end.year, month_end.month, month_end.day, tzinfo=CST) + timedelta(days=1)
        logger.info(
            "聊天分析月报开始 month={}~{} days={} clear={}",
            month_start.isoformat(),
            month_end.isoformat(),
            len(month_days),
            clear_existing,
        )

        month_events = await self.repository.list_month_events(month_start, month_end)
        fingerprint = self._month_fingerprint(month_start, month_events)
        if clear_existing:
            await self.repository.delete_month_report(month_end)
            await self.db.flush()
            report = ChatAnalysisReport(
                report_date=month_end,
                time_slot=MONTH_SLOT,
                status="generating",
                source_fingerprint=fingerprint,
                scan_window_start=scan_start,
                scan_window_end=scan_end,
                prompt_version="monthly",
            )
            self.db.add(report)
        else:
            existing = await self.repository.get_by_date_and_slot(month_end, MONTH_SLOT)
            if existing is None:
                report = ChatAnalysisReport(
                    report_date=month_end,
                    time_slot=MONTH_SLOT,
                    status="generating",
                    source_fingerprint=fingerprint,
                    scan_window_start=scan_start,
                    scan_window_end=scan_end,
                    prompt_version="monthly",
                )
                self.db.add(report)
            else:
                existing.status = "generating"
                existing.source_fingerprint = fingerprint
                existing.scan_window_start = scan_start
                existing.scan_window_end = scan_end
                existing.last_error = None
                report = existing
        await self.db.commit()

        try:
            # 1. 事件类指标：区间 SQL 聚合（等价于各日报槽位数字求和）
            overview = await self.repository.aggregate_overview_range(month_start, month_end)
            customer_volume = await self.repository.aggregate_customer_volume_range(month_start, month_end)

            # 2. 消息量逐日逐槽重放（与日报计数口径一致）+ 整月原始消息（行为数据用）
            bound_counts, all_counts, month_groups = await self._replay_month_message_counts(month_days, month_events)

            # 3. 员工时效双轨（配对事件+群·日）+ 员工群回复统计（纯消息口径：发送即计入，
            #    不受绑定过滤；回复量为群·日——每自然日每群记 1 整月累加，日期取消息 msgtime）
            attribution_events = self._project_attribution_events(month_events)
            staff_snapshot = await self.report_service._aggregate_staff_timeliness(
                attribution_events, bound_counts, all_counts, distinct_by_day=True
            )
            group_reply_stats = await self.report_service._aggregate_group_reply_stats(
                month_groups, all_counts, distinct_by_day=True
            )

            # 4. 行为数据：整月原始消息全日口径（与日报行为数据同算法）
            behavior = self.report_service._compute_behavior_analysis(month_groups)

            # 5. 实施/回访纪要：整月窗口复用来源适配与解析（skip_llm=True，纯算法零 LLM、无点评；
            #    spec: report-minutes「月报整月聚合」「月报不生成点评」）
            minutes_payload, _ = await self.report_service._compute_minutes(month_groups, skip_llm=True)

            # 6. 对应性核对：重放消息量 vs 当月日报存量统计求和，不一致仅告警
            await self._check_daily_correspondence(month_days, bound_counts, all_counts)

            # 7. 写回 JSON 字段（LLM 栏目留空，月报不调用大模型）
            report.overview_json = overview
            report.staff_snapshot_json = staff_snapshot
            report.group_reply_stats_json = group_reply_stats
            report.customer_volume_json = {"items": customer_volume}
            report.behavior_analysis_json = behavior
            report.minutes_json = minutes_payload
            report.status = "succeeded"
            report.generated_at = datetime.now(timezone.utc)
            await self.db.commit()
            try:
                from app.services.chat_report_share_service import ChatReportShareService

                await ChatReportShareService(self.db).invalidate(month_end.isoformat(), MONTH_SLOT)
            except Exception as share_exc:  # noqa: BLE001
                logger.warning(
                    "月报分享失效处理跳过: month={} error_type={} error={}",
                    month_start.isoformat(),
                    type(share_exc).__name__,
                    str(share_exc),
                )
            logger.info(
                "聊天分析月报完成 month={} result=succeeded events={} elapsed_seconds={:.3f}",
                month_start.isoformat(),
                len(month_events),
                monotonic() - started_at,
            )
            return "succeeded"
        except Exception as exc:
            await self.db.rollback()
            await self.repository.delete_month_report(month_end)
            failed = ChatAnalysisReport(
                report_date=month_end,
                time_slot=MONTH_SLOT,
                status="failed",
                source_fingerprint=fingerprint,
                scan_window_start=scan_start,
                scan_window_end=scan_end,
                prompt_version="monthly",
                last_error=type(exc).__name__[:200],
            )
            self.db.add(failed)
            await self.db.commit()
            logger.opt(exception=True).warning(
                "聊天分析月报完成 month={} result=failed error_type={} error={}",
                month_start.isoformat(),
                type(exc).__name__,
                str(exc),
            )
            return "failed"

    async def _replay_month_message_counts(
        self, month_days: List[date], month_events: List[Any]
    ) -> Tuple[Dict[str, int], Dict[str, int], List[Tuple[str, str, List[Dict[str, Any]]]]]:
        """
        逐日逐槽重放日报的消息计数口径并按月求和，同时收集整月过滤后的群消息。

        重放口径与日报 process_slot 一致：normalize → 通知过滤 → 连续重复去重 →
        （时段窗口 ∪ 该槽事件 reply_msgid 集合）计数；绑定口径逐槽解析值班绑定。

        :param month_days: 当月日期列表
        :type month_days: List[date]
        :param month_events: 当月全部日报事件
        :type month_events: List[Any]
        :return: (绑定群口径月度消息量, 全群口径月度消息量, 整月过滤后群消息列表)
        :rtype: Tuple[Dict[str, int], Dict[str, int], List[Tuple[str, str, List[Dict[str, Any]]]]]
        """
        events_by_key: Dict[Tuple[date, str], List[Any]] = {}
        for e in month_events:
            events_by_key.setdefault((e.report_date, e.time_slot), []).append(e)

        burst_threshold = settings.CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD
        bound_total: Counter = Counter()
        all_total: Counter = Counter()
        month_groups: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        chat_repo = ChatRecordRepository(self.db)
        for day in month_days:
            records = await chat_repo.list_completed_by_date(day)
            if not records:
                continue
            groups_for_day: List[Tuple[str, str, List[Dict[str, Any]]]] = []
            for rec in records:
                normalized = self.report_service.normalize_messages(rec.messages_json or [])
                filtered_notices = self.report_service._drop_notice_messages(normalized)
                deduped = self.report_service._dedup_bursts(filtered_notices, burst_threshold)
                groups_for_day.append((rec.roomid, rec.room_name or "", deduped))
            month_groups.extend(groups_for_day)
            room_pairs = [(rec.roomid, rec.room_name or "") for rec in records]
            for slot in MONTH_REPORT_SLOTS:
                slot_start_ms, slot_end_ms = self.report_service._slot_window_ms(day, slot)
                reply_msgids = {e.reply_msgid for e in events_by_key.get((day, slot), []) if e.reply_msgid}
                bindings_map = await map_roomid_to_bound_responders(self.db, room_pairs, slot)
                bound_total.update(
                    self.report_service._compute_bound_staff_message_counts(
                        groups_for_day, bindings_map, slot_start_ms, slot_end_ms, extra_reply_msgids=reply_msgids
                    )
                )
                all_total.update(
                    self.report_service._compute_staff_message_counts(
                        groups_for_day, slot_start_ms, slot_end_ms, extra_reply_msgids=reply_msgids
                    )
                )
        return dict(bound_total), dict(all_total), month_groups

    @staticmethod
    def _project_attribution_events(month_events: List[Any]) -> List[AttributionEvent]:
        """
        把月度 ORM 事件投影为归责事件（与日报 process_slot 投影一致）。

        :param month_events: 当月全部日报事件
        :type month_events: List[Any]
        :return: 归责事件列表
        :rtype: List[AttributionEvent]
        """
        return [
            AttributionEvent(
                staff_id=e.staff_id,
                staff_name=e.staff_name,
                department_id=e.department_id,
                responder_wx_user_id=e.responder_wx_user_id,
                roomid=e.roomid,
                responsibility_mode=e.responsibility_mode,
                reply_duration_seconds=e.reply_duration_seconds,
                is_timeout=e.is_timeout,
                responder_type=e.responder_type,
                assigned_staff_id=e.assigned_staff_id,
                report_date=e.report_date,
            )
            for e in month_events
        ]

    async def _check_daily_correspondence(
        self,
        month_days: List[date],
        replayed_bound: Dict[str, int],
        replayed_all: Dict[str, int],
    ) -> None:
        """
        对应性核对：重放消息量 vs 当月日报存量统计按回复人求和，不一致输出告警日志。

        日报生成时刻的值班绑定与月末重放可能不同（月中调整绑定），此处仅暴露差异供运营解释，
        不阻断月报产出。日报缺失/未成功的日槽跳过（其数据以重放口径为准）。

        :param month_days: 当月日期列表
        :type month_days: List[date]
        :param replayed_bound: 重放的绑定群口径消息量（wx → 数量）
        :type replayed_bound: Dict[str, int]
        :param replayed_all: 重放的全群口径消息量（wx → 数量）
        :type replayed_all: Dict[str, int]
        :return: None
        :rtype: None
        """
        staff_sum: Dict[str, int] = {}
        group_sum: Dict[str, int] = {}
        for day in month_days:
            for slot in MONTH_REPORT_SLOTS:
                report = await self.repository.get_by_date_and_slot(day, slot)
                if report is None or report.status != "succeeded":
                    continue
                snapshot = report.staff_snapshot_json or {}
                exclusive = snapshot.get("exclusive") or {}
                staffs = list(exclusive.get("unassigned_department_staffs") or [])
                for dept in exclusive.get("departments") or []:
                    staffs.extend(dept.get("staffs") or [])
                for s in staffs:
                    wx = s.get("responder_wx_user_id")
                    if wx:
                        staff_sum[wx] = staff_sum.get(wx, 0) + int(s.get("message_count") or 0)
                for s in (snapshot.get("shared") or {}).get("individual_contrib") or []:
                    wx = s.get("responder_wx_user_id")
                    if wx:
                        staff_sum[wx] = staff_sum.get(wx, 0) + int(s.get("message_count") or 0)
                for item in (report.group_reply_stats_json or {}).get("items") or []:
                    wx = item.get("responder_wx_user_id")
                    if wx:
                        group_sum[wx] = group_sum.get(wx, 0) + int(item.get("message_count") or 0)

        self._warn_diff("staff_timeliness_bound", staff_sum, replayed_bound)
        self._warn_diff("group_reply_stats_all", group_sum, replayed_all)

    @staticmethod
    def _warn_diff(scope: str, daily_sum: Dict[str, int], replayed: Dict[str, int]) -> None:
        """
        比较两份 wx → 数量 映射，存在差异时输出告警日志。

        :param scope: 核对范围标识（员工时效绑定口径 / 群回复统计全群口径）
        :type scope: str
        :param daily_sum: 日报存量统计求和
        :type daily_sum: Dict[str, int]
        :param replayed: 月报重放结果
        :type replayed: Dict[str, int]
        :return: None
        :rtype: None
        """
        keys = set(daily_sum) | set(replayed)
        diffs = {
            wx: (daily_sum.get(wx, 0), replayed.get(wx, 0))
            for wx in sorted(keys)
            if daily_sum.get(wx, 0) != replayed.get(wx, 0)
        }
        if diffs:
            logger.warning(
                "月报消息量与日报存量统计存在差异（值班绑定月中变更等所致，供运营解释）: "
                "scope={} diffs(wx: (daily, monthly))={}",
                scope,
                diffs,
            )

    @staticmethod
    def _month_fingerprint(month_start: date, month_events: List[Any]) -> str:
        """
        基于月内各 (日期, 时段) 事件计数构建稳定 SHA-256 指纹（列非空约束占位）。

        :param month_start: 月首日
        :type month_start: date
        :param month_events: 当月全部日报事件
        :type month_events: List[Any]
        :return: 十六进制指纹
        :rtype: str
        """
        counter: Counter = Counter()
        for e in month_events:
            counter[(e.report_date.isoformat(), e.time_slot)] += 1
        payload = json.dumps(
            {"month": month_start.isoformat(), "slots": sorted(counter.items())},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
