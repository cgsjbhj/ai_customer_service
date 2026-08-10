#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/runner.py
# @Author: 万思磊
# @Date: 2026/8/6
# @Desc: 定时任务公共运行时 — 统一 DB session 生命周期、异常边界、结构化日志

from dataclasses import dataclass
from time import monotonic
from typing import Any

from app.core.database import AsyncSessionLocal
from scheduler.registry import TaskSpec
from utils.logger_setup import logger


@dataclass
class TaskContext:
    """
    任务运行上下文。

    :param db: AsyncSession 实例（needs_db=False 时为 None）
    """

    db: Any  # AsyncSession | None


async def run_task(spec: TaskSpec, reraise: bool = False) -> None:
    """
    统一任务执行入口：开始/完成/失败结构化日志 + 异常捕获 + AsyncSessionLocal 生命周期。

    默认吞异常（asyncz 调度场景，避免单任务失败拖垮调度循环）；``reraise=True`` 时异常在
    记完日志后重新抛出，供手动重跑入口捕获以反映进程退出码。

    :param spec: 任务规格
    :type spec: TaskSpec
    :param reraise: True 时任务异常在记完日志后重新抛出；默认 False 不上抛
    :type reraise: bool
    :return: None
    :rtype: None
    """
    started_at = monotonic()
    logger.info("定时任务开始: id={} name={}", spec.id, spec.name)
    try:
        if spec.needs_db:
            async with AsyncSessionLocal() as db:
                await spec.func(TaskContext(db=db))
        else:
            await spec.func(TaskContext(db=None))
        logger.info(
            "定时任务完成: id={} elapsed={:.2f}s",
            spec.id,
            monotonic() - started_at,
        )
    except Exception:
        logger.exception(
            "定时任务失败: id={} elapsed={:.2f}s",
            spec.id,
            monotonic() - started_at,
        )
        if reraise:
            raise  # 手动重跑场景：让异常上抛，由调用方据退出码反馈成败
        # 默认不上抛：避免 asyncz 内部不可观测的失败；异常已记完整 traceback
