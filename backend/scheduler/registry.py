#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/registry.py
# @Author: 万思磊
# @Date: 2026/8/6
# @Desc: 定时任务注册表 — 装饰器自描述元数据，新增任务无需改 scheduler.py

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List

TaskFunc = Callable[[Any], Any]  # async (TaskContext) -> None


@dataclass(frozen=True)
class TaskSpec:
    """定时任务规格：函数 + 元数据，由 @task 装饰器声明。

    :param func: 任务协程函数，签名 (ctx: TaskContext) -> None
    :param id: 任务唯一 ID（用于 RedisStore 持久化，禁止变更）
    :param name: 人类可读名称（日志展示）
    :param trigger: 触发器类型，默认 "cron"
    :param trigger_args: 触发器参数（如 hour="3", minute="0"）
    :param needs_db: True 时 runner 注入 AsyncSession 到 ctx；False 时 ctx.db=None
    """

    func: TaskFunc
    id: str
    name: str
    trigger: str = "cron"
    trigger_args: Dict[str, Any] = field(default_factory=dict)
    needs_db: bool = True


_REGISTRY: List[TaskSpec] = []


def task(
    id: str,
    name: str,
    *,
    trigger: str = "cron",
    needs_db: bool = True,
    **trigger_args: Any,
) -> Callable[[TaskFunc], TaskFunc]:
    """
    任务装饰器：把被装饰函数连同元数据推入注册表，函数本身仍可直接调用。

    :param id: 任务唯一 ID
    :param name: 人类可读名称
    :param trigger: 触发器类型，默认 "cron"
    :param needs_db: 是否需要 runner 注入 AsyncSession
    :param trigger_args: 触发器参数（hour/minute 等）
    :return: 装饰器函数
    :rtype: Callable[[TaskFunc], TaskFunc]
    """

    def deco(func: TaskFunc) -> TaskFunc:
        _REGISTRY.append(
            TaskSpec(
                func=func,
                id=id,
                name=name,
                trigger=trigger,
                trigger_args=dict(trigger_args),
                needs_db=needs_db,
            )
        )
        return func

    return deco


def all_tasks() -> List[TaskSpec]:
    """
    返回已注册的全部任务规格（按注册顺序）。

    :return: TaskSpec 列表
    :rtype: List[TaskSpec]
    """
    return list(_REGISTRY)
