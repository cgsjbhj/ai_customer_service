#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_reply_timeout_remind.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒路由/聚合/推送单测 + 扫描任务开关行为
#        （spec: reply-timeout-reminder「提醒路由」「多群聚合推送」「超时判定」开关场景）

from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

from app.repositories.room_binding import ResponderResolution
from app.services.reply_timeout_remind import build_remind_content, route_and_push
from app.services.reply_timeout_state import TimedOutTurn
from scheduler.reply_timeout.scan_task import reply_timeout_scan
from scheduler.runner import TaskContext

NOW_MS = 1760000900000
THRESHOLD_S = 900


def _turn(roomid: str, first_at: int, excerpt: str = "何时发货？", room_name: str = "客户群A") -> TimedOutTurn:
    return TimedOutTurn(roomid=roomid, first_at=first_at, excerpt=excerpt, room_name=room_name)


class PushRecorder:
    """推送函数替身：记录 (接收人, 内容)；可指定必然失败的接收人。"""

    def __init__(self, fail_users: Tuple[str, ...] = ()) -> None:
        self.calls: List[Tuple[List[str], str]] = []
        self.fail_users = set(fail_users)

    async def __call__(self, to_user: List[str], content: str) -> Any:
        if to_user[0] in self.fail_users:
            raise RuntimeError("push failed")
        self.calls.append((to_user, content))
        return MagicMock(ok=True)


async def _route(
    turns: List[TimedOutTurn], responders: Dict[str, ResponderResolution], recorder: PushRecorder
) -> Dict[str, Any]:
    repo_cls = MagicMock()
    repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
    # 群名现查（rooms 主数据）：返回空结果 → 走回合状态里的群名兜底，与推送兜底语义一致
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
    with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
        return await route_and_push(db, turns, NOW_MS, push=recorder)


class TestRouteAndPush:
    """路由与聚合推送。"""

    async def test_single_bound_room_reminds_owner(self) -> None:
        """单人绑定群：仅提醒负责人, 内容含群名/等待时长/摘要。"""
        recorder = PushRecorder()
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1})
        }
        turns = [_turn("wr_1", NOW_MS - (THRESHOLD_S + 60) * 1000)]

        summary = await _route(turns, responders, recorder)

        assert summary["reminded_rooms"] == 1 and summary["recipients"] == 1 and summary["unbound_rooms"] == 0
        assert len(recorder.calls) == 1
        to_user, content = recorder.calls[0]
        assert to_user == ["staff_a"]
        assert "【客户群A】已等待 16 分钟：何时发货？" in content

    async def test_multi_bound_room_reminds_all(self) -> None:
        """多人绑定群：全员各自收到提醒（部门展开同理, 并集口径）。"""
        recorder = PushRecorder()
        responders = {
            "wr_1": ResponderResolution(
                responder_wx_user_ids={"a", "b", "c"}, mode="shared", responder_staff_ids={1, 2, 3}
            )
        }
        turns = [_turn("wr_1", NOW_MS - (THRESHOLD_S + 60) * 1000)]

        await _route(turns, responders, recorder)

        assert sorted(to[0][0] for to in recorder.calls) == ["a", "b", "c"]

    async def test_multi_rooms_same_user_aggregated_into_one(self) -> None:
        """多群聚合成一条：同一负责人名下 3 个超时群合并为一条消息。"""
        recorder = PushRecorder()
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1}),
            "wr_2": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1}),
            "wr_3": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1}),
        }
        turns = [
            _turn("wr_1", NOW_MS - (THRESHOLD_S + 60) * 1000, room_name="群一"),
            _turn("wr_2", NOW_MS - (THRESHOLD_S + 120) * 1000, room_name="群二"),
            _turn("wr_3", NOW_MS - (THRESHOLD_S + 30) * 1000, room_name="群三"),
        ]

        summary = await _route(turns, responders, recorder)

        assert len(recorder.calls) == 1
        content = recorder.calls[0][1]
        assert "群一" in content and "群二" in content and "群三" in content
        assert summary["reminded_rooms"] == 3

    async def test_unbound_room_skipped_and_counted(self) -> None:
        """无绑定群：不推送不报错, 计入未绑定治理口径。"""
        recorder = PushRecorder()
        turns = [_turn("wr_none", NOW_MS - (THRESHOLD_S + 60) * 1000)]

        summary = await _route(turns, {}, recorder)

        assert recorder.calls == []
        assert summary["unbound_rooms"] == 1 and summary["reminded_rooms"] == 0

    async def test_push_failure_continues_others(self) -> None:
        """某接收人推送失败：记日志继续其余接收人, 失败者计入 failed。"""
        recorder = PushRecorder(fail_users=("bad_user",))
        responders = {
            "wr_1": ResponderResolution(responder_wx_user_ids={"bad_user"}, mode="exclusive", responder_staff_ids={1}),
            "wr_2": ResponderResolution(responder_wx_user_ids={"good_user"}, mode="exclusive", responder_staff_ids={2}),
        }
        turns = [
            _turn("wr_1", NOW_MS - (THRESHOLD_S + 60) * 1000),
            _turn("wr_2", NOW_MS - (THRESHOLD_S + 60) * 1000),
        ]

        summary = await _route(turns, responders, recorder)

        assert [to[0][0] for to in recorder.calls] == ["good_user"]
        assert summary["failed"] == ["bad_user"]


class TestRemindContent:
    """聚合文案构造。"""

    def test_content_lines(self) -> None:
        """标题 + 每群一行（群名/等待分钟/摘要）。"""
        rooms = [
            {"roomid": "wr_1", "room_name": "客户群A", "waited_seconds": 960, "excerpt": "何时发货？"},
            {"roomid": "wr_2", "room_name": "", "waited_seconds": 90, "excerpt": "[image]"},
        ]
        content = build_remind_content(rooms, NOW_MS)

        assert content.startswith("**超时未回复提醒**")
        assert "【客户群A】已等待 16 分钟：何时发货？" in content
        assert "【wr_2】已等待 2 分钟：[image]" in content  # 90s 向上取整到 2 分钟


class TestScanTask:
    """扫描任务：开关门控行为。"""

    async def test_disabled_skips_everything(self) -> None:
        """开关关闭：不扫描不推送（空转）。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=False, threshold_seconds=THRESHOLD_S)
        )
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutStateV2") as state_cls,
        ):
            _db = MagicMock()
            _db.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
            _db.commit = AsyncMock()
            await reply_timeout_scan(TaskContext(db=_db))

        state_cls.return_value.scan_timed_out.assert_not_called()

    async def test_enabled_scans_and_pushes(self) -> None:
        """开关开启：扫描超时回合并走路由推送。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=True, threshold_seconds=THRESHOLD_S)
        )
        cfg_service.get_timeout_rules = AsyncMock(return_value=([], []))
        cfg_service.get_admin_group_config = AsyncMock(return_value={"enabled": False, "webhook_url": ""})
        turns = [_turn("wr_1", 1)]
        state = MagicMock()
        state.scan_timed_out_v2 = AsyncMock(return_value=turns)
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutStateV2", return_value=state),
            patch(
                "scheduler.reply_timeout.scan_task.route_and_push_v2", new=AsyncMock(return_value={"pushed": 1})
            ) as push,
        ):
            _db = MagicMock()
            _db.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
            _db.commit = AsyncMock()
            await reply_timeout_scan(TaskContext(db=_db))

        state.scan_timed_out_v2.assert_awaited_once()
        push.assert_awaited_once()
        assert push.await_args.args[1] == turns

    async def test_enabled_but_no_timeout_no_push(self) -> None:
        """开关开启但无超时回合：不推送。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=True, threshold_seconds=THRESHOLD_S)
        )
        cfg_service.get_timeout_rules = AsyncMock(return_value=([], []))
        cfg_service.get_admin_group_config = AsyncMock(return_value={"enabled": False, "webhook_url": ""})
        state = MagicMock()
        state.scan_timed_out_v2 = AsyncMock(return_value=[])
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutStateV2", return_value=state),
            patch("scheduler.reply_timeout.scan_task.route_and_push_v2", new=AsyncMock()) as push,
        ):
            _db = MagicMock()
            _db.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
            _db.commit = AsyncMock()
            await reply_timeout_scan(TaskContext(db=_db))

        push.assert_not_called()

    async def test_min_threshold_includes_duty_rules(self) -> None:
        """扫描取回合窗口取全体规则最小阈值：值班规则 300s < 全局 600s → min_ms=300_000（design D4）。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(return_value=MagicMock(enabled=True, threshold_seconds=600))
        cfg_service.get_timeout_rules = AsyncMock(
            return_value=(
                [
                    {"type": "duty", "name": "值班", "threshold_seconds": 300, "notify_wx_ids": ["d"]},
                    {"name": "普通", "staff_wx_ids": ["a"], "threshold_seconds": 900},
                ],
                [],
            )
        )
        cfg_service.get_admin_group_config = AsyncMock(return_value={"enabled": False, "webhook_url": ""})
        state = MagicMock()
        state.scan_timed_out_v2 = AsyncMock(return_value=[])
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutStateV2", return_value=state),
        ):
            _db_g = MagicMock()
            _db_g.execute = AsyncMock(return_value=MagicMock(all=lambda: []))
            await reply_timeout_scan(TaskContext(db=_db_g))

        state.scan_timed_out_v2.assert_awaited_once()
        assert state.scan_timed_out_v2.await_args.args[1] == 300_000


class TestRouteAndPushV2:
    """v2 按人判档：分档先后提醒 / 已提醒人跳过 / 事件成对落库 / 全员完标记。"""

    @staticmethod
    def _v2_turn(roomid: str, first_at: int, reminded: List[str]) -> Any:
        from app.services.reply_timeout_state import TimedOutTurn

        return TimedOutTurn(
            roomid=roomid, first_at=first_at, excerpt="何时发货？", room_name="客户群A", reminded_wx=reminded
        )

    async def test_tiered_remind_in_order(self, db_session) -> None:
        """同群双人：5 分钟档甲先提醒, 10 分钟档乙未到点不提醒（同轮）。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="fast_a", name="甲", is_active=True))
        db_session.add(Staff(wx_user_id="slow_b", name="乙", is_active=True))
        await db_session.flush()
        responders = {
            "wr_t": ResponderResolution(
                responder_wx_user_ids={"fast_a", "slow_b"}, mode="shared", responder_staff_ids={1, 2}
            )
        }
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        recorder = PushRecorder()
        marks = MagicMock()
        marks.mark_person_reminded = AsyncMock()
        marks.mark_all_reminded = AsyncMock()
        rules = [
            {"name": "甲-5分钟", "staff_wx_ids": ["fast_a"], "threshold_seconds": 300},
            {"name": "乙-10分钟", "staff_wx_ids": ["slow_b"], "threshold_seconds": 600},
        ]
        from app.services.reply_timeout_remind import route_and_push_v2

        # 等待 11 分钟: 5 分钟档已过 阈值300+缓冲300, 10 分钟档(600+300=900s)未到点
        waited_11min_first = NOW_MS - 11 * 60 * 1000
        turn = self._v2_turn("wr_t", waited_11min_first, [])
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks)

        assert summary["reminded"] == 1 and summary["events_created"] == 1
        assert recorder.calls and recorder.calls[0][0] == ["fast_a"]
        assert "甲-5分钟" in recorder.calls[0][1]
        marks.mark_all_reminded.assert_not_awaited()  # 乙未到点, 回合保留

    async def test_reminded_person_skipped(self, db_session) -> None:
        """已提醒人（reminded_wx 含甲）不再重复提醒, 乙到点后提醒乙并全员完。"""
        from app.models.staff import Staff

        db_session.add(Staff(wx_user_id="fast_a", name="甲", is_active=True))
        db_session.add(Staff(wx_user_id="slow_b", name="乙", is_active=True))
        await db_session.flush()
        responders = {
            "wr_t": ResponderResolution(
                responder_wx_user_ids={"fast_a", "slow_b"}, mode="shared", responder_staff_ids={1, 2}
            )
        }
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        recorder = PushRecorder()
        marks = MagicMock()
        marks.mark_person_reminded = AsyncMock()
        marks.mark_all_reminded = AsyncMock()
        rules = [
            {"name": "甲-5分钟", "staff_wx_ids": ["fast_a"], "threshold_seconds": 300},
            {"name": "乙-10分钟", "staff_wx_ids": ["slow_b"], "threshold_seconds": 600},
        ]
        from app.services.reply_timeout_remind import route_and_push_v2

        turn = self._v2_turn("wr_t", NOW_MS - 16 * 60 * 1000, ["fast_a"])  # 甲已提醒; 16 分钟过乙档 600+缓冲300
        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks)

        assert summary["reminded"] == 1
        assert recorder.calls[0][0] == ["slow_b"]  # 只乙
        marks.mark_all_reminded.assert_awaited_once()  # 全员完
        await db_session.flush()
        from sqlalchemy import select

        from app.models.reply_timeout_event import ReplyTimeoutEvent

        events = (
            (await db_session.execute(select(ReplyTimeoutEvent).where(ReplyTimeoutEvent.roomid == "wr_t")))
            .scalars()
            .all()
        )
        assert len(events) == 1 and events[0].staff_wx_id == "slow_b" and events[0].status == "pending_reply"


class TestFreshRoomName:
    """6.1 群名实时化：推送展示以 rooms 主数据为准（回合旧名仅兜底）。"""

    async def test_push_uses_fresh_room_name(self, db_session) -> None:
        """群已改名（rooms 新名）但回合 hash 存旧名：推送/事件使用新名。"""
        from app.models.room import Room
        from app.services.reply_timeout_state import TimedOutTurn

        db_session.add(Room(roomid="wr_fresh", room_name="1Z（高）新名群"))
        await db_session.flush()
        responders = {
            "wr_fresh": ResponderResolution(
                responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1}
            )
        }
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        recorder = PushRecorder()
        marks = MagicMock()
        marks.mark_person_reminded = AsyncMock()
        marks.mark_all_reminded = AsyncMock()
        turn = TimedOutTurn(
            roomid="wr_fresh",
            first_at=NOW_MS - 1300 * 1000,  # 1300s 过默认档 900+缓冲300（同步周期 5 分钟）
            excerpt="何时发货？",
            room_name="Z（贝）旧名群",
            reminded_wx=[],
        )
        from app.services.reply_timeout_remind import route_and_push_v2

        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            await route_and_push_v2(db_session, [turn], NOW_MS, [], 900, push=recorder, state=marks)

        assert "1Z（高）新名群" in recorder.calls[0][1]
        assert "Z（贝）旧名群" not in recorder.calls[0][1]
        from sqlalchemy import select as sa_select

        from app.models.reply_timeout_event import ReplyTimeoutEvent

        events = (
            (await db_session.execute(sa_select(ReplyTimeoutEvent).where(ReplyTimeoutEvent.roomid == "wr_fresh")))
            .scalars()
            .all()
        )
        assert events and events[0].room_name == "1Z（高）新名群"


class TestIngestGrace:
    """采集缓冲（防误报）：判定需超过 阈值+一个采集周期, 容忍增量同步延迟内的回复仍能拦下提醒。

    背景（2026-11-16 生产事件 1443）：回复在阈值内发出但采集周期(5min)未覆盖,
    扫描轮先于回复入库触发提醒 → 误报。缓冲=CHAT_SYNC_INTERVAL_MINUTES。
    """

    @staticmethod
    def _grace_turn(first_at: int) -> TimedOutTurn:
        return TimedOutTurn(roomid="wr_g", first_at=first_at, excerpt="何时发货？", room_name="客户群A", reminded_wx=[])

    @staticmethod
    def _grace_deps() -> Tuple[Any, Any, Any]:
        responders = {
            "wr_g": ResponderResolution(responder_wx_user_ids={"staff_a"}, mode="exclusive", responder_staff_ids={1})
        }
        repo_cls = MagicMock()
        repo_cls.return_value.resolve_responders = AsyncMock(return_value=responders)
        recorder = PushRecorder()
        marks = MagicMock()
        marks.mark_person_reminded = AsyncMock()
        marks.mark_all_reminded = AsyncMock()
        return repo_cls, recorder, marks

    async def test_within_grace_not_reminded(self, db_session) -> None:
        """到阈值但未过缓冲（300s 档等到 6 分钟）：不提醒不落事件, 回合保留。"""
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks = self._grace_deps()
        rules = [{"name": "甲-5分钟", "staff_wx_ids": ["staff_a"], "threshold_seconds": 300}]
        turn = self._grace_turn(NOW_MS - 6 * 60 * 1000)  # 360s: ≥300 但 <300+300

        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks)

        assert summary["reminded"] == 0 and summary["events_created"] == 0
        assert recorder.calls == []
        marks.mark_all_reminded.assert_not_awaited()

    async def test_past_grace_reminded(self, db_session) -> None:
        """超过阈值+缓冲（300s 档等到 12 分钟）：正常提醒, 事件阈值仍记规则档 300s。"""
        from sqlalchemy import select

        from app.models.reply_timeout_event import ReplyTimeoutEvent
        from app.services.reply_timeout_remind import route_and_push_v2

        repo_cls, recorder, marks = self._grace_deps()
        rules = [{"name": "甲-5分钟", "staff_wx_ids": ["staff_a"], "threshold_seconds": 300}]
        turn = self._grace_turn(NOW_MS - 12 * 60 * 1000)  # 720s: ≥300+300

        with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
            summary = await route_and_push_v2(db_session, [turn], NOW_MS, rules, 900, push=recorder, state=marks)

        assert summary["reminded"] == 1 and summary["events_created"] == 1
        assert recorder.calls and recorder.calls[0][0] == ["staff_a"]
        marks.mark_all_reminded.assert_awaited_once()
        events = (
            (await db_session.execute(select(ReplyTimeoutEvent).where(ReplyTimeoutEvent.roomid == "wr_g")))
            .scalars()
            .all()
        )
        assert events and events[0].threshold_seconds == 300


class TestScanTaskStaffNameSnapshot:
    """扫描任务接线：构建 wx→姓名映射传入 v2 路由, 事件快照 staff_name 不再为空。"""

    async def test_scan_passes_staff_name_map(self) -> None:
        """开关开启：从 staffs 表取在职映射, 以 staff_name_by_wx 传入 route_and_push_v2。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=True, threshold_seconds=THRESHOLD_S)
        )
        cfg_service.get_timeout_rules = AsyncMock(return_value=([], []))
        cfg_service.get_admin_group_config = AsyncMock(return_value={"enabled": False, "webhook_url": ""})
        state = MagicMock()
        state.scan_timed_out_v2 = AsyncMock(return_value=[_turn("wr_1", 1)])
        _db = MagicMock()
        _db.execute = AsyncMock(return_value=MagicMock(all=lambda: [("ZengJia", "曾佳")]))
        _db.commit = AsyncMock()
        push_mock = AsyncMock(return_value={"pushed": 0})
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutStateV2", return_value=state),
            patch("scheduler.reply_timeout.scan_task.route_and_push_v2", new=push_mock) as push,
        ):
            await reply_timeout_scan(TaskContext(db=_db))

        assert push.await_args.kwargs.get("staff_name_by_wx") == {"ZengJia": "曾佳"}
