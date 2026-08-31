#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_run_chat_analysis_monthly.py
# @Author: Wsl
# @Date: 2026/8/31
# @Desc: 月报手动脚本单测 — 参数解析与月份解析

from datetime import date

import pytest

from scripts.run_chat_analysis_monthly import parse_args, resolve_month


class TestParseArgs:
    """CLI 参数解析。"""

    def test_defaults(self) -> None:
        """缺省：无 month、clear 关闭、push 关闭。"""
        args = parse_args([])
        assert args.month is None
        assert args.clear is False
        assert args.push is False

    def test_month_clear_push_flags(self) -> None:
        """--month/--clear/--push 正确落位。"""
        args = parse_args(["--month", "2026-08", "--clear", "--push"])
        assert args.month == "2026-08"
        assert args.clear is True
        assert args.push is True


class TestResolveMonth:
    """月份字符串解析。"""

    def test_valid_month(self) -> None:
        """YYYY-MM 解析为该月 1 日。"""
        assert resolve_month("2026-08") == date(2026, 8, 1)
        assert resolve_month("2026-01") == date(2026, 1, 1)

    def test_invalid_month_exits_with_code_2(self) -> None:
        """非法月份字符串退出码 2。"""
        with pytest.raises(SystemExit) as exc_info:
            resolve_month("2026/08")
        assert exc_info.value.code == 2
        with pytest.raises(SystemExit) as exc_info:
            resolve_month("2026-13")
        assert exc_info.value.code == 2
