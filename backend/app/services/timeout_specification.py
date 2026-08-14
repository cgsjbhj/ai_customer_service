#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: timeout_specification.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 超时判定规约 — 等待时长 >= 阈值即超时（纯时间单一口径，全系统唯一超时判定）

from typing import Optional


class TimeoutSpecification:
    """
    超时判定规约（Specification 模式）。

    以「客户发送 → 负责人首回复」的纯等待时长是否超过单一阈值作为唯一超时口径，
    取代历史的多级分桶评价。事件落库的 ``is_timeout`` 与所有超时统计/清单均委托本规约。

    :ivar threshold_seconds: 超时阈值（秒）
    :ivar threshold_seconds: int
    """

    def __init__(self, threshold_seconds: int) -> None:
        self.threshold_seconds = threshold_seconds

    def is_satisfied(self, duration_seconds: Optional[int]) -> Optional[bool]:
        """
        判定是否超时。

        :param duration_seconds: 回复等待时长（秒）；未回复为 None
        :type duration_seconds: Optional[int]
        :return: 已回复且超时→True；已回复未超时→False；未回复(None)→None
        :rtype: Optional[bool]
        """
        if duration_seconds is None:
            return None
        return duration_seconds >= self.threshold_seconds
