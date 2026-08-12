#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: tests/unit/test_rerun_task.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: scripts/rerun_task.py 单元测试 — run_task reraise 双路径、fail-fast、退出码

from typing import Dict, List, Optional

import pytest

from scheduler.registry import TaskSpec
from scheduler.runner import TaskContext, run_task

# ─ run_task reraise 双路径 ────────────────────────────────────


class TestRunTaskReraise:
    """run_task 的 reraise 参数：默认吞异常，reraise=True 时上抛"""

    async def test_default_swallows_exception(self) -> None:
        """默认（不传 reraise）：任务抛异常时 run_task 吞掉，不上抛"""

        async def boom(ctx: TaskContext) -> None:
            raise RuntimeError("kaboom")

        spec = TaskSpec(func=boom, id="t_boom", name="BOOM", trigger_args={}, needs_db=False)
        await run_task(spec)  # 不应上抛

    async def test_reraise_false_swallows_exception(self) -> None:
        """reraise=False 显式传入：同样吞异常"""

        async def boom(ctx: TaskContext) -> None:
            raise RuntimeError("kaboom")

        spec = TaskSpec(func=boom, id="t_boom_f", name="BOOM_F", trigger_args={}, needs_db=False)
        await run_task(spec, reraise=False)  # 不应上抛

    async def test_reraise_true_propagates_exception(self) -> None:
        """reraise=True：任务抛异常时 run_task 重新抛出原异常"""

        async def boom(ctx: TaskContext) -> None:
            raise RuntimeError("kaboom")

        spec = TaskSpec(func=boom, id="t_boom_t", name="BOOM_T", trigger_args={}, needs_db=False)
        with pytest.raises(RuntimeError, match="kaboom"):
            await run_task(spec, reraise=True)


# ─ _run_selected 串行 fail-fast ───────────────────────────────


class TestFailFast:
    """_run_selected：任一失败即停，返回退出码"""

    async def test_failure_stops_subsequent_tasks(self) -> None:
        """第 2 个任务失败时，第 3 个任务不被调用，返回退出码 1"""
        from scripts.rerun_task import _run_selected

        calls: List[str] = []

        async def first(ctx: TaskContext) -> None:
            calls.append("first")

        async def second(ctx: TaskContext) -> None:
            calls.append("second")
            raise RuntimeError("boom")

        async def third(ctx: TaskContext) -> None:
            calls.append("third")

        specs = [
            TaskSpec(func=first, id="t1", name="一", trigger_args={}, needs_db=False),
            TaskSpec(func=second, id="t2", name="二", trigger_args={}, needs_db=False),
            TaskSpec(func=third, id="t3", name="三", trigger_args={}, needs_db=False),
        ]
        exit_code = await _run_selected(specs)
        assert exit_code == 1
        assert calls == ["first", "second"]  # third 未被调用

    async def test_all_success_returns_zero(self) -> None:
        """全部成功返回退出码 0"""
        from scripts.rerun_task import _run_selected

        async def ok(ctx: TaskContext) -> None:
            return None

        specs = [
            TaskSpec(func=ok, id="a", name="A", trigger_args={}, needs_db=False),
            TaskSpec(func=ok, id="b", name="B", trigger_args={}, needs_db=False),
        ]
        assert await _run_selected(specs) == 0


# ─ main 退出码 ────────────────────────────────────────────────


class TestExitCodes:
    """main 退出码：0 成功 / 1 失败 / 2 参数或 id 错误"""

    def test_unknown_id_exits_two(self, capsys: pytest.CaptureFixture[str]) -> None:
        """未知任务 id：打印可用清单并 exit 2"""
        from scripts.rerun_task import main

        with pytest.raises(SystemExit) as exc:
            main(["--task", "nonexistent_xyz_12345"])
        assert exc.value.code == 2
        out = capsys.readouterr().out
        assert "可重跑任务清单" in out

    def test_missing_mode_exits_two(self, capsys: pytest.CaptureFixture[str]) -> None:
        """未提供任何模式：argparse 报错 exit 2"""
        from scripts.rerun_task import main

        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code == 2

    def test_mutually_exclusive_exits_two(self, capsys: pytest.CaptureFixture[str]) -> None:
        """--list 与 --all 互斥：argparse 报错 exit 2"""
        from scripts.rerun_task import main

        with pytest.raises(SystemExit) as exc:
            main(["--list", "--all"])
        assert exc.value.code == 2


# ─ order_by_schedule 排序 ─────────────────────────────────────


def _spec(
    sid: str,
    hour: Optional[int] = None,
    minute: Optional[int] = None,
    trigger: str = "cron",
) -> TaskSpec:
    """
    构造测试用任务规格。

    :param sid: 任务 id
    :param hour: cron 小时（传入会转为字符串塞入 trigger_args）
    :param minute: cron 分钟
    :param trigger: 触发器类型
    :return: 不连 DB 的 TaskSpec
    """

    async def _noop(ctx: TaskContext) -> None:
        return None

    trigger_args: Dict[str, str] = {}
    if hour is not None:
        trigger_args["hour"] = str(hour)
    if minute is not None:
        trigger_args["minute"] = str(minute)
    return TaskSpec(
        func=_noop,
        id=sid,
        name=sid,
        trigger=trigger,
        trigger_args=trigger_args,
        needs_db=False,
    )


class TestOrderBySchedule:
    """order_by_schedule：cron 先后 + 同时刻 tie-break + interval 降级"""

    def test_cron_order_by_time(self) -> None:
        """01:00 先于 03:00 执行"""
        from scripts.rerun_task import order_by_schedule

        specs = [
            _spec("summary", hour=3, minute=0),
            _spec("sync", hour=1, minute=0),
        ]
        assert [s.id for s in order_by_schedule(specs)] == ["sync", "summary"]

    def test_same_cron_tiebreak_by_input_order(self) -> None:
        """同 cron 时刻按入参顺序（注册序）稳定 tie-break"""
        from scripts.rerun_task import order_by_schedule

        specs = [
            _spec("report", hour=3, minute=0),
            _spec("summary", hour=3, minute=0),
        ]
        assert [s.id for s in order_by_schedule(specs)] == ["report", "summary"]
        # 入参顺序反转则结果反转
        specs_rev = [
            _spec("summary", hour=3, minute=0),
            _spec("report", hour=3, minute=0),
        ]
        assert [s.id for s in order_by_schedule(specs_rev)] == ["summary", "report"]

    def test_registry_order_sync_report_summary(self) -> None:
        """模拟 --all 注册顺序 [sync, report, summary] → 恒定 [sync, report, summary]"""
        from scripts.rerun_task import order_by_schedule

        specs = [
            _spec("daily_chat_sync", hour=1, minute=0),
            _spec("daily_chat_analysis_report", hour=3, minute=0),
            _spec("daily_chat_summary", hour=3, minute=0),
        ]
        assert [s.id for s in order_by_schedule(specs)] == [
            "daily_chat_sync",
            "daily_chat_analysis_report",
            "daily_chat_summary",
        ]

    def test_interval_sorted_after_cron(self) -> None:
        """interval（缺 hour/minute）排到所有 cron 任务之后"""
        from scripts.rerun_task import order_by_schedule

        specs = [
            _spec("cleanup", trigger="interval"),
            _spec("sync", hour=1, minute=0),
        ]
        assert [s.id for s in order_by_schedule(specs)] == ["sync", "cleanup"]

    def test_does_not_mutate_input(self) -> None:
        """不修改入参列表"""
        from scripts.rerun_task import order_by_schedule

        specs = [
            _spec("summary", hour=3, minute=0),
            _spec("sync", hour=1, minute=0),
        ]
        original_ids = [s.id for s in specs]
        order_by_schedule(specs)
        assert [s.id for s in specs] == original_ids
