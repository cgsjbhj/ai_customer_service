#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_monthly.py
# @Author: Wsl
# @Date: 2026/8/31
# @Desc: 聊天分析月报服务单测 — month 槽落库 / 无 LLM 栏目 / 幂等重建 / 对应性核对告警

from datetime import date, datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.chat_analysis_monthly import (
    ChatAnalysisMonthlyService,
    _month_days,
    _month_end,
)
from app.services.chat_analysis_report import CST, ChatAnalysisReportService


def _month_event(day: date, slot: str, **kw: Any) -> SimpleNamespace:
    """
    构造月度事件轻量对象。
    :param day: 事件报告日期
    :type day: date
    :param slot: 时段
    :type slot: str
    :param kw: 其余字段覆盖
    :type kw: Any
    :return: 事件命名空间
    :rtype: SimpleNamespace
    """
    base: Dict[str, Any] = {
        "report_date": day,
        "time_slot": slot,
        "staff_id": 1,
        "staff_name": "张志高",
        "department_id": 10,
        "responder_wx_user_id": "wx_zzg",
        "roomid": "room-1",
        "responsibility_mode": "exclusive",
        "reply_duration_seconds": 3160,
        "is_timeout": True,
        "responder_type": 2,
        "assigned_staff_id": None,
        "reply_msgid": f"reply-{day.isoformat()}-{slot}",
    }
    base.update(kw)
    return SimpleNamespace(**base)


def _make_service() -> Tuple[ChatAnalysisMonthlyService, MagicMock]:
    """
    构造打桩后的月报服务（仓储与日报服务助手全部 mock，不触库）。
    :return: (服务实例, db mock)
    :rtype: Tuple[ChatAnalysisMonthlyService, MagicMock]
    """
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisMonthlyService(db)
    service.repository.list_month_events = AsyncMock(return_value=[])
    service.repository.aggregate_overview_range = AsyncMock(return_value={"total_turns": 0})
    service.repository.aggregate_customer_volume_range = AsyncMock(return_value=[])
    service.repository.delete_month_report = AsyncMock(return_value=0)
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.report_service._aggregate_staff_timeliness = AsyncMock(
        return_value={"exclusive": {}, "shared": {}, "unmatched_responders": []}
    )
    service.report_service._aggregate_group_reply_stats = AsyncMock(return_value={"items": []})
    service.report_service._compute_behavior_analysis = MagicMock(return_value={})
    # 默认无实施组配置（纪要零条目、不触 repo）；整月纪要用例按需恢复真实实现
    service.report_service._collect_minutes_entries = AsyncMock(return_value=([], []))
    return service, db


class TestMonthHelpers:
    """月末/日期列表计算。"""

    def test_month_end_handles_year_boundary(self) -> None:
        """12 月跨年边界：2026-12 的月末为 2026-12-31。"""
        assert _month_end(date(2026, 12, 1)) == date(2026, 12, 31)
        assert _month_end(date(2026, 2, 1)) == date(2026, 2, 28)
        assert _month_end(date(2028, 2, 1)) == date(2028, 2, 29)

    def test_month_days_covers_whole_month(self) -> None:
        """8 月返回 31 天，首末日正确。"""
        days = _month_days(date(2026, 8, 1))
        assert len(days) == 31
        assert days[0] == date(2026, 8, 1)
        assert days[-1] == date(2026, 8, 31)


class TestProcessMonth:
    """process_month：month 槽落库、无 LLM 栏目、幂等重建。"""

    async def test_success_writes_month_slot_report(self) -> None:
        """成功路径：先定向删旧月报，落库 time_slot=month、report_date=月末，LLM 栏目留空。"""
        service, db = _make_service()
        events = [_month_event(date(2026, 8, 30), "day"), _month_event(date(2026, 8, 30), "evening")]
        service.repository.list_month_events = AsyncMock(return_value=events)
        service._replay_month_message_counts = AsyncMock(return_value=({"wx_zzg": 2}, {"wx_zzg": 2}, []))

        result = await service.process_month(date(2026, 8, 1))

        assert result == "succeeded"
        service.repository.delete_month_report.assert_any_await(date(2026, 8, 31))
        report = db.add.call_args[0][0]
        assert report.time_slot == "month"
        assert report.report_date == date(2026, 8, 31)
        assert report.status == "succeeded"
        assert report.prompt_version == "monthly"
        # 纯统计栏目写回；LLM 栏目留空（月报不调用大模型）
        assert report.overview_json == {"total_turns": 0}
        assert report.staff_snapshot_json == {"exclusive": {}, "shared": {}, "unmatched_responders": []}
        assert report.group_reply_stats_json == {"items": []}
        assert report.customer_volume_json == {"items": []}
        assert report.behavior_analysis_json == {}
        assert report.demand_analysis_json is None
        assert report.requirement_analysis_json is None
        assert report.product_issues_json is None
        assert report.service_quality_json is None

    async def test_minutes_monthly_aggregation_no_llm(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """
        整月纪要聚合：跨日多条按实施组分块、条目无点评（comment=None）、全程零 LLM 调用。
        """
        service, db = _make_service()
        # 恢复真实纪要识别（_make_service 默认打桩为空实施组）
        service.report_service._collect_minutes_entries = ChatAnalysisReportService._collect_minutes_entries.__get__(
            service.report_service
        )
        ig_repo_cls = MagicMock()
        ig_repo_cls.return_value.list_active_with_members = AsyncMock(
            return_value=[
                (
                    SimpleNamespace(id=1, name="实施一组"),
                    [SimpleNamespace(id=9, name="孟然", wx_user_id="wx_member", department_id=None)],
                )
            ]
        )
        staff_repo_cls = MagicMock()
        staff_repo_cls.return_value.map_active_by_wx_user_ids = AsyncMock(
            return_value={"wx_member": SimpleNamespace(id=9, name="孟然", department_id=None)}
        )
        monkeypatch.setattr("app.services.chat_analysis_report.ImplementationGroupRepository", ig_repo_cls)
        monkeypatch.setattr("app.services.chat_analysis_report.StaffRepository", staff_repo_cls)
        map_invoke_mock = AsyncMock(side_effect=AssertionError("月报不得发起点评 LLM 调用"))
        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", map_invoke_mock)

        def _msg(msgid: str, day: int, content: str) -> Dict[str, Any]:
            return {
                "msgid": msgid,
                "sender_type": 2,
                "from_user": "wx_member",
                "from_user_name": "孟然",
                "msgtime": int(datetime(2026, 8, day, 10, 0, tzinfo=CST).timestamp() * 1000),
                "content": content,
            }

        month_groups: List[Tuple[str, str, List[Dict[str, Any]]]] = [
            (
                "wr_1",
                "实施服务群",
                [
                    _msg("m0810", 10, "【##实施纪要##】一、基本信息\n客户名：太原嘉多悦"),
                    _msg("m0820a", 20, "【##实施纪要##】一、基本信息\n客户名：武汉华杨"),
                    _msg("m0820b", 20, "【##回访纪要##】一、基本信息\n客户名：海南鸿骏"),
                ],
            )
        ]
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, month_groups))

        result = await service.process_month(date(2026, 8, 1))

        assert result == "succeeded"
        report = db.add.call_args[0][0]
        minutes = report.minutes_json
        items = minutes["groups"][0]["members"][0]["items"]
        assert minutes["stats"]["impl_count"] == 2 and minutes["stats"]["visit_count"] == 1
        assert [i["type"] for i in items] == ["implementation", "implementation", "visit"]  # 跨日多条
        assert all(i["comment"] is None for i in items)  # 月报无点评字段
        map_invoke_mock.assert_not_awaited()  # 全程零 LLM

    async def test_replay_receives_month_days_and_events(self) -> None:
        """重放函数收到当月全部日期与月度事件。"""
        service, _db = _make_service()
        events = [_month_event(date(2026, 8, 15), "day")]
        service.repository.list_month_events = AsyncMock(return_value=events)
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, []))

        await service.process_month(date(2026, 8, 1))

        args = service._replay_month_message_counts.await_args.args
        assert args[0][0] == date(2026, 8, 1)
        assert len(args[0]) == 31
        assert args[1] is events

    async def test_failure_marks_failed_row(self) -> None:
        """聚合异常时返回 failed，落库 failed 月报行并记录错误类型。"""
        service, db = _make_service()
        service._replay_month_message_counts = AsyncMock(side_effect=RuntimeError("boom"))

        result = await service.process_month(date(2026, 8, 1))

        assert result == "failed"
        report = db.add.call_args[0][0]
        assert report.status == "failed"
        assert report.last_error == "RuntimeError"
        assert report.time_slot == "month"

    async def test_idempotent_rerun_deletes_existing_month_row(self) -> None:
        """重跑先定向删除既有月报行（delete_month_report 至少一次成功路径调用）。"""
        service, _db = _make_service()
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, []))

        await service.process_month(date(2026, 8, 1))

        assert service.repository.delete_month_report.await_count >= 1
        service.repository.delete_month_report.assert_any_await(date(2026, 8, 31))

    async def test_clear_false_reuses_existing_row_without_delete(self) -> None:
        """clear_existing=False：不删除既有月报行，复用该行并写回结果。"""
        service, db = _make_service()
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, []))
        existing = SimpleNamespace(
            report_date=date(2026, 8, 31),
            time_slot="month",
            status="succeeded",
            source_fingerprint="old",
            scan_window_start=None,
            scan_window_end=None,
            last_error="OldError",
            overview_json=None,
            staff_snapshot_json=None,
            group_reply_stats_json=None,
            customer_volume_json=None,
            behavior_analysis_json=None,
            demand_analysis_json=None,
            product_issues_json=None,
            service_quality_json=None,
            prompt_version="monthly",
        )

        async def fake_get(d: date, slot: str) -> Any:
            if slot == "month":
                return existing
            return None

        service.repository.get_by_date_and_slot = AsyncMock(side_effect=fake_get)

        result = await service.process_month(date(2026, 8, 1), clear_existing=False)

        assert result == "succeeded"
        # 复用模式不删行、不新增行
        service.repository.delete_month_report.assert_not_awaited()
        db.add.assert_not_called()
        # 既有行被复用并写回成功结果
        assert existing.status == "succeeded"
        assert existing.last_error is None
        assert existing.overview_json == {"total_turns": 0}

    async def test_clear_false_creates_row_when_absent(self) -> None:
        """clear_existing=False 且月报不存在时新建行（不删除任何记录）。"""
        service, db = _make_service()
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, []))

        result = await service.process_month(date(2026, 8, 1), clear_existing=False)

        assert result == "succeeded"
        service.repository.delete_month_report.assert_not_awaited()
        report = db.add.call_args[0][0]
        assert report.time_slot == "month"
        assert report.status == "succeeded"

    async def test_aggregates_pass_room_day_scope(self) -> None:
        """两处聚合调用均传 distinct_by_day=True（月报群·日口径）。"""
        service, _db = _make_service()
        service._replay_month_message_counts = AsyncMock(return_value=({}, {}, []))

        await service.process_month(date(2026, 8, 1))

        assert service.report_service._aggregate_staff_timeliness.await_args.kwargs.get("distinct_by_day") is True
        assert service.report_service._aggregate_group_reply_stats.await_args.kwargs.get("distinct_by_day") is True

    async def test_group_reply_stats_message_scope_end_to_end(self) -> None:
        """
        真实聚合链路（纯消息口径）：整月过滤后消息按群·日聚合——同群跨 2 日记 2、
        同日 day/evening 只记 1；不依赖配对事件（events 为空亦计入，不受绑定过滤）。
        :return: None
        :rtype: None
        """

        def _msg_at(day: int, hour: int) -> Dict[str, Any]:
            ts = int(datetime(2026, 8, day, hour, 0, tzinfo=CST).timestamp() * 1000)
            return {
                "msgid": f"m-{day}-{hour}",
                "sender_type": 2,
                "from_user": "wx_zzg",
                "from_user_name": "张志高",
                "msgtime": ts,
                "content": "x",
            }

        service, db = _make_service()
        service.repository.list_month_events = AsyncMock(return_value=[])  # 无任何配对事件
        month_groups: List[Tuple[str, str, List[Dict[str, Any]]]] = [
            ("room-1", "群一", [_msg_at(1, 10), _msg_at(2, 10)]),
            ("room-1", "群一", [_msg_at(2, 21)]),  # 同日 evening 槽，与同日 day 消息不重复计
        ]
        service._replay_month_message_counts = AsyncMock(return_value=({}, {"wx_zzg": 3}, month_groups))
        # 群回复统计走真实实现（部门名/在职主数据打桩，不触库），员工时效保持 mock
        real_report_service = ChatAnalysisReportService(db)  # type: ignore[arg-type]

        async def _stub_map(department_ids: List[int]) -> Dict[int, str]:
            return {10: "交付服务组"}

        async def _stub_staff(wx_user_ids: List[str]) -> Dict[str, Any]:
            return {"wx_zzg": SimpleNamespace(name="张志高", department_id=10)}

        real_report_service._map_department_names = _stub_map  # type: ignore[method-assign]
        real_report_service._map_active_staff_by_wx = _stub_staff  # type: ignore[method-assign]
        real_report_service._aggregate_staff_timeliness = AsyncMock(  # type: ignore[method-assign]
            return_value={"exclusive": {}, "shared": {}, "unmatched_responders": []}
        )
        # 无实施组配置（纪要零条目，不触 repo），与 _make_service 默认口径一致
        real_report_service._collect_minutes_entries = AsyncMock(return_value=([], []))
        service.report_service = real_report_service

        result = await service.process_month(date(2026, 8, 1))

        assert result == "succeeded"
        report = db.add.call_args[0][0]
        items = report.group_reply_stats_json["items"]
        assert len(items) == 1
        assert items[0]["responder_wx_user_id"] == "wx_zzg"
        assert items[0]["staff_name"] == "张志高"
        assert items[0]["replied_room_count"] == 2
        assert items[0]["message_count"] == 3


class TestCorrespondenceCheck:
    """对应性核对：重放消息量 vs 日报存量统计求和，不一致告警。"""

    @staticmethod
    def _daily_report(staff_items: List[Dict[str, Any]], group_items: List[Dict[str, Any]]) -> SimpleNamespace:
        """构造带统计 JSON 的日报命名空间。"""
        return SimpleNamespace(
            status="succeeded",
            staff_snapshot_json={
                "exclusive": {"departments": [{"staffs": staff_items}], "unassigned_department_staffs": []},
                "shared": {"individual_contrib": []},
            },
            group_reply_stats_json={"items": group_items},
        )

    async def test_matching_sums_do_not_warn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """重放与日报求和一致时不告警。"""
        warnings: List[Any] = []
        monkeypatch.setattr(
            "app.services.chat_analysis_monthly.logger",
            SimpleNamespace(warning=lambda *a, **k: warnings.append(a)),
        )
        service, _db = _make_service()
        day = date(2026, 8, 1)
        report = self._daily_report(
            [{"responder_wx_user_id": "wx_a", "message_count": 5}],
            [{"responder_wx_user_id": "wx_a", "message_count": 7}],
        )

        async def fake_get(d: date, slot: str) -> Any:
            return report if slot == "day" else None

        service.repository.get_by_date_and_slot = AsyncMock(side_effect=fake_get)

        await service._check_daily_correspondence([day], {"wx_a": 5}, {"wx_a": 7})

        assert warnings == []

    async def test_mismatch_warns_with_diff(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """重放与日报求和不一致时输出含差异详情的告警。"""
        warnings: List[Any] = []
        monkeypatch.setattr(
            "app.services.chat_analysis_monthly.logger",
            SimpleNamespace(warning=lambda *a, **k: warnings.append(a)),
        )
        service, _db = _make_service()
        day = date(2026, 8, 1)
        report = self._daily_report(
            [{"responder_wx_user_id": "wx_a", "message_count": 5}],
            [{"responder_wx_user_id": "wx_a", "message_count": 7}],
        )

        async def fake_get(d: date, slot: str) -> Any:
            return report if slot == "day" else None

        service.repository.get_by_date_and_slot = AsyncMock(side_effect=fake_get)

        await service._check_daily_correspondence([day], {"wx_a": 6}, {"wx_a": 7})

        assert len(warnings) == 1  # 仅员工时效绑定口径告警（群回复口径一致不告警）

    async def test_failed_daily_report_skipped(self) -> None:
        """非 succeeded 日报跳过核对（不读取其 JSON）。"""
        service, _db = _make_service()
        service.repository.get_by_date_and_slot = AsyncMock(return_value=SimpleNamespace(status="failed"))
        # 不应抛错；两口径均为空
        await service._check_daily_correspondence([date(2026, 8, 1)], {}, {})


class TestMonthFingerprint:
    """月度指纹稳定性。"""

    def test_same_events_same_fingerprint(self) -> None:
        """相同事件集合指纹一致；事件计数变化指纹变化。"""
        events = [_month_event(date(2026, 8, 1), "day"), _month_event(date(2026, 8, 2), "evening")]
        first = ChatAnalysisMonthlyService._month_fingerprint(date(2026, 8, 1), events)
        second = ChatAnalysisMonthlyService._month_fingerprint(date(2026, 8, 1), list(events))
        assert first == second
        assert len(first) == 64

        more = events + [_month_event(date(2026, 8, 3), "day")]
        assert ChatAnalysisMonthlyService._month_fingerprint(date(2026, 8, 1), more) != first


class TestMonthlyTaskClearParam:
    """调度任务定时口径：process_month 固定 clear_existing=True（清除已有记录重建）。"""

    async def test_task_passes_clear_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """run_monthly_chat_analysis_report 以 clear_existing=True 调用 process_month。"""
        from scheduler.chat_analysis import monthly_report_task as task_mod
        from scheduler.runner import TaskContext

        captured: Dict[str, Any] = {}
        service = MagicMock()
        service.process_month = AsyncMock(return_value="succeeded")

        async def capture(month_start, **kw):  # type: ignore[no-untyped-def]
            captured["month_start"] = month_start
            captured.update(kw)
            return "succeeded"

        service.process_month = AsyncMock(side_effect=capture)
        monkeypatch.setattr(task_mod, "ChatAnalysisMonthlyService", lambda _db: service)
        cfg_service = MagicMock()
        cfg_service.get_report_push_config = AsyncMock(return_value=MagicMock(enabled=False, receivers=[]))
        monkeypatch.setattr(task_mod, "SystemConfigService", MagicMock(return_value=cfg_service))
        ctx = MagicMock(spec=TaskContext)
        ctx.db = AsyncMock()

        await task_mod.run_monthly_chat_analysis_report(ctx)

        assert captured.get("clear_existing") is True
