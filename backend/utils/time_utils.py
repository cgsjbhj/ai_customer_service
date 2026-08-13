#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: time_utils.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 时间工具函数 — 毫秒时间戳、东八区时区基准与日期取值
import time
from datetime import date, datetime, timedelta, timezone

# 东八区（中国标准时间，无夏令时）— 消息归日与 today 取值的统一时区基准，
# 不依赖服务器/容器本地时区
CST: timezone = timezone(timedelta(hours=8))


def _now_ms() -> int:
    """
    当前时间的毫秒级时间戳

    :return: 当前时间的毫秒时间戳
    :rtype: int
    """
    return int(time.time() * 1000)


def today_cst() -> date:
    """
    取东八区当前日期

    与消息 msgtime 归日（固定东八区）的基准一致，不依赖服务器本地时区，
    避免容器/CI 跑 UTC 时 date.today() 返回 UTC 日期导致与 collect_date 错位。

    :return: 东八区当前日期
    :rtype: date
    """
    return datetime.now(CST).date()
