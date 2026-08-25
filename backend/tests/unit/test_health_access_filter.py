#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_health_access_filter.py
# @Author: 金松
# @Date: 2026/8/25
# @Desc: HealthAccessFilter 单元测试 — /health access 日志被丢弃, 其余请求日志放行

import logging

from utils.health_access_filter import HealthAccessFilter, setup_health_access_filter


def _make_record(args: object) -> logging.LogRecord:
    """
    构造带 args 的模拟日志记录
    :param args: record.args 内容
    :type args: object
    :return: 日志记录
    :rtype: logging.LogRecord
    """
    return logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/1.1" %d',
        args=args,
        exc_info=None,
    )


class TestHealthAccessFilter:
    """HealthAccessFilter 行为测试"""

    def setup_method(self) -> None:
        self.filter = HealthAccessFilter()

    def test_health_get_dropped(self) -> None:
        """GET /health 的 access 日志应被丢弃"""
        record = _make_record(("172.20.4.1:39560", "GET", "/health", "1.1", 200))
        assert self.filter.filter(record) is False

    def test_health_head_dropped(self) -> None:
        """HEAD /health 的 access 日志应被丢弃"""
        record = _make_record(("172.20.4.1:39560", "HEAD", "/health", "1.1", 200))
        assert self.filter.filter(record) is False

    def test_other_path_passed(self) -> None:
        """非 /health 路径的 access 日志应放行"""
        record = _make_record(("172.20.4.1:39560", "POST", "/login", "1.1", 200))
        assert self.filter.filter(record) is True

    def test_health_with_querystring_passed(self) -> None:
        """带查询串的 /health?xxx 不等于 /health, 按原样放行"""
        record = _make_record(("172.20.4.1:39560", "GET", "/health?probe=1", "1.1", 200))
        assert self.filter.filter(record) is True

    def test_malformed_args_passed(self) -> None:
        """args 结构异常时保守放行, 不误伤正常日志"""
        record = _make_record(None)
        assert self.filter.filter(record) is True

    def test_setup_mounts_filter(self) -> None:
        """setup 后 uvicorn.access logger 上应存在 HealthAccessFilter"""
        access_logger = logging.getLogger("uvicorn.access")
        before = [f for f in access_logger.filters if isinstance(f, HealthAccessFilter)]
        for f in before:
            access_logger.removeFilter(f)
        setup_health_access_filter()
        mounted = [f for f in access_logger.filters if isinstance(f, HealthAccessFilter)]
        assert len(mounted) == 1
