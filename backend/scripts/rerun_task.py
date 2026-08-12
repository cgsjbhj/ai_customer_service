#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scripts/rerun_task.py
# @Author: 金松
# @Date: 2026/8/10
# @Desc: 定时任务通用重跑入口 — 按 cron 触发先后排序后串行 fail-fast 重跑，复用 run_task

# isort: off
import argparse
import asyncio
import contextlib
import ctypes
import os
import sys
import traceback
from pathlib import Path
from typing import List, Optional, Tuple

# 自举 backend 根目录到 sys.path，允许直接 `python scripts/rerun_task.py` 执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ⚠ 预加载 C-SDK: 必须在 load_task_modules() (会触发 jieba.initialize) 之前直接 CDLL，
#    否则 jieba 先加载致 libc 堆分配器不一致 -> free(): invalid pointer (仅 python:3.12-slim 容器)。
#    重跑器与 scheduler/main.py 启动顺序保持一致 (详见 scheduler/main.py 注释)。
with contextlib.suppress(OSError):
    ctypes.CDLL(os.environ.get("WEWORK_SDK_LIB_PATH", "./lib/libWeWorkFinanceSdk_C.so"))
# isort: on

from scheduler.registry import TaskSpec, all_tasks
from scheduler.runner import run_task
from scheduler.scheduler import load_task_modules
from utils.logger_setup import logger


def _cron_display(spec: TaskSpec) -> str:
    """
    格式化任务的触发时间为展示串。

    :param spec: 任务规格
    :type spec: TaskSpec
    :return: cron 任务返回 ``HH:MM``；非 cron（缺 hour/minute）返回 ``trigger=<类型>``
    :rtype: str
    """
    hour = spec.trigger_args.get("hour")
    minute = spec.trigger_args.get("minute")
    if hour is None or minute is None:
        return f"trigger={spec.trigger}"
    return f"{int(hour):02d}:{int(minute):02d}"


def order_by_schedule(specs: List[TaskSpec]) -> List[TaskSpec]:
    """
    按定时任务执行的先后顺序排序。

    排序键为 ``(hour, minute, index)``：

    - cron 任务按触发时间先后（``hour``/``minute`` 取自 ``spec.trigger_args``，字符串转 int）；
    - 同一 cron 时刻的多个任务，按入参顺序（即 registry 注册顺序）做稳定 tie-break；
    - 缺失 ``hour``/``minute`` 的任务（如 interval 触发器）排到所有 cron 任务之后，彼此按入参顺序。

    :param specs: 待排序的任务规格列表（入参顺序即注册顺序，用于 tie-break）
    :type specs: List[TaskSpec]
    :return: 排序后的新列表（不修改入参）
    :rtype: List[TaskSpec]

    """
    sentinel = 99

    def _key(item: Tuple[int, TaskSpec]) -> Tuple[int, int, int]:
        """
        构造排序键：缺 ``hour``/``minute`` 时以哨兵值排到最后。

        :param item: ``(index, spec)`` 二元组
        :type item: Tuple[int, TaskSpec]
        :return: ``(hour_key, minute_key, index)``
        :rtype: Tuple[int, int, int]
        """
        index, spec = item
        hour = spec.trigger_args.get("hour")
        minute = spec.trigger_args.get("minute")
        hour_key = int(hour) if hour is not None else sentinel
        minute_key = int(minute) if minute is not None else sentinel
        return (hour_key, minute_key, index)

    return [spec for _, spec in sorted(enumerate(specs), key=_key)]


def _select_by_ids(task_ids: List[str]) -> Tuple[List[TaskSpec], List[str]]:
    """
    按 id 从注册表选取任务规格，保持注册顺序。

    :param task_ids: 期望重跑的任务 id 列表
    :type task_ids: List[str]
    :return: ``(命中的规格列表[保持注册顺序], 未命中的 id 列表)``
    :rtype: Tuple[List[TaskSpec], List[str]]
    """
    spec_map = {spec.id: spec for spec in all_tasks()}
    selected: List[TaskSpec] = []
    unknown: List[str] = []
    for tid in task_ids:
        spec = spec_map.get(tid)
        if spec is None:
            unknown.append(tid)
        else:
            selected.append(spec)
    return selected, unknown


def _print_task_table(specs: List[TaskSpec]) -> None:
    """
    打印任务清单（id / cron / 名称）到标准输出。

    :param specs: 任务规格列表
    :type specs: List[TaskSpec]
    :return: None
    :rtype: None
    """
    print("可重跑任务清单:")
    print(f"{'id':<32} {'cron':<14} 名称")
    for spec in specs:
        print(f"{spec.id:<32} {_cron_display(spec):<14} {spec.name}")


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """
    解析命令行参数。三个模式互斥且必选其一：``--list`` / ``--task`` / ``--all``。

    :param argv: 可选参数列表（测试注入用），默认走 ``sys.argv``
    :type argv: Optional[List[str]]
    :return: 解析后的参数
    :rtype: argparse.Namespace
    """
    parser = argparse.ArgumentParser(description="定时任务通用重跑入口（按 cron 先后串行 fail-fast，复用 run_task）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="列出所有可重跑任务后退出")
    group.add_argument(
        "--task",
        nargs="+",
        metavar="ID",
        help="重跑指定任务（可多个，自动按 cron 排序）",
    )
    group.add_argument("--all", action="store_true", help="重跑全部已启用任务")
    return parser.parse_args(argv)


async def _run_selected(ordered: List[TaskSpec]) -> int:
    """
    串行执行已排序任务，任一失败即停止（fail-fast）。

    :param ordered: 已按 cron 先后排序的任务规格列表
    :type ordered: List[TaskSpec]
    :return: 退出码 — 0 全部成功；1 任一失败
    :rtype: int
    """
    for spec in ordered:
        try:
            await run_task(spec, reraise=True)
        except Exception:
            traceback.print_exc()
            logger.error("任务失败，fail-fast 停止后续任务: id={}", spec.id)
            return 1
    return 0


def main(argv: Optional[List[str]] = None) -> None:
    """
    CLI 主入口：解析参数 → 加载任务模块 → 选任务 → 排序 → 串行 fail-fast 执行。

    退出码：0 全部成功；1 执行失败；2 任务 id 不存在或参数错误。

    :param argv: 可选参数列表（测试注入用），默认走 ``sys.argv``
    :type argv: Optional[List[str]]
    :return: None
    :rtype: None
    """
    args = _parse_args(argv)
    # 必须先触发 @task 注册，否则 all_tasks() 为空（与 run_scheduler 启动顺序一致）
    load_task_modules()

    if args.list:
        _print_task_table(all_tasks())
        sys.exit(0)

    if args.all:
        selected: List[TaskSpec] = list(all_tasks())
        unknown: List[str] = []
    else:
        selected, unknown = _select_by_ids(args.task)

    if unknown:
        logger.error("未知任务 id: {}", unknown)
        _print_task_table(all_tasks())
        sys.exit(2)

    if not selected:
        logger.error("没有可重跑的任务")
        sys.exit(2)

    ordered = order_by_schedule(selected)
    plan = " → ".join(f"{s.id}({_cron_display(s)})" for s in ordered)
    logger.info("重跑执行计划(按 cron 先后): {}", plan)

    exit_code = asyncio.run(_run_selected(ordered))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
