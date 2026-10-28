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
    with patch("app.services.reply_timeout_remind.RoomBindingRepository", repo_cls):
        return await route_and_push(MagicMock(), turns, NOW_MS, push=recorder)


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
        assert "【wr_2】已等待 1 分钟：[image]" in content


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
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutState") as state_cls,
        ):
            await reply_timeout_scan(TaskContext(db=MagicMock()))

        state_cls.return_value.scan_timed_out.assert_not_called()

    async def test_enabled_scans_and_pushes(self) -> None:
        """开关开启：扫描超时回合并走路由推送。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=True, threshold_seconds=THRESHOLD_S)
        )
        turns = [_turn("wr_1", 1)]
        state = MagicMock()
        state.scan_timed_out = AsyncMock(return_value=turns)
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutState", return_value=state),
            patch(
                "scheduler.reply_timeout.scan_task.route_and_push", new=AsyncMock(return_value={"pushed": 1})
            ) as push,
        ):
            await reply_timeout_scan(TaskContext(db=MagicMock()))

        state.scan_timed_out.assert_awaited_once()
        push.assert_awaited_once()
        assert push.await_args.args[1] == turns

    async def test_enabled_but_no_timeout_no_push(self) -> None:
        """开关开启但无超时回合：不推送。"""
        cfg_service = MagicMock()
        cfg_service.get_reply_timeout_config = AsyncMock(
            return_value=MagicMock(enabled=True, threshold_seconds=THRESHOLD_S)
        )
        state = MagicMock()
        state.scan_timed_out = AsyncMock(return_value=[])
        with (
            patch("scheduler.reply_timeout.scan_task.SystemConfigService", return_value=cfg_service),
            patch("scheduler.reply_timeout.scan_task.ReplyTimeoutState", return_value=state),
            patch("scheduler.reply_timeout.scan_task.route_and_push", new=AsyncMock()) as push,
        ):
            await reply_timeout_scan(TaskContext(db=MagicMock()))

        push.assert_not_called()
