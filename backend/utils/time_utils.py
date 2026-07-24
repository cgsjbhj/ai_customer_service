#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: time_utils.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 时间工具函数
import time


def _now_ms() -> int:
    """当前时间的毫秒级时间戳"""
    return int(time.time() * 1000)
