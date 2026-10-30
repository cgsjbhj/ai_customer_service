#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_reply_timeout_rules.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时规则引擎单测 — 分人分档 / 关键词限定 / 时段 / 通知对象 / 默认回落 / 白名单
#        （spec: reply-timeout-rules「超时判定」「结束语白名单」）

from datetime import datetime
from typing import Any, Dict, List

from app.services.reply_timeout_rules import is_whitelisted, min_threshold_ms, resolve_tiers

NOW = datetime(2026, 10, 30, 10, 0, 0)  # 周五 10:00

RULES: List[Dict[str, Any]] = [
    {"name": "陆羽-5分钟", "staff_wx_ids": ["luyu"], "threshold_seconds": 300},
    {"name": "张志高-10分钟", "staff_wx_ids": ["zhangzhigao"], "threshold_seconds": 600},
    {"name": "VIP群-3分钟", "staff_wx_ids": ["luyu", "zhangzhigao"], "threshold_seconds": 180, "room_keyword": "VIP"},
    {
        "name": "工作时间档",
        "staff_wx_ids": ["tangbei"],
        "threshold_seconds": 420,
        "schedule": {"weekdays": [1, 2, 3, 4, 5], "start": "09:00", "end": "18:00"},
    },
]


def _resolve(bound: List[str], room_name: str = "普通群", rules=None, now=NOW):
    return resolve_tiers(room_name, bound, rules if rules is not None else RULES, now, 900)


class TestResolveTiers:
    """分人分档解析。"""

    def test_same_room_different_tiers(self) -> None:
        """同群不同档：陆羽 5 分钟、张志高 10 分钟。"""
        tiers = _resolve(["luyu", "zhangzhigao"])
        assert tiers["luyu"][0] == 300 and tiers["luyu"][1] == "陆羽-5分钟"
        assert tiers["zhangzhigao"][0] == 600 and tiers["zhangzhigao"][1] == "张志高-10分钟"

    def test_no_rule_falls_back_default(self) -> None:
        """无适用规则：回落全局默认 900。"""
        tiers = _resolve(["nobody"])
        assert tiers["nobody"] == (900, "默认", None)

    def test_keyword_scopes_rule(self) -> None:
        """关键词规则只在命中群生效：VIP 群 180, 非VIP群不适用。"""
        vip = _resolve(["luyu"], room_name="【VIP】大客户群")
        normal = _resolve(["luyu"], room_name="普通客户群")
        assert vip["luyu"][0] == 180
        assert normal["luyu"][0] == 300

    def test_schedule_outside_workhours(self) -> None:
        """时段外规则不适用：周末/夜间回落默认。"""
        weekend = _resolve(["tangbei"], now=datetime(2026, 11, 1, 10, 0, 0))  # 周日
        night = _resolve(["tangbei"], now=datetime(2026, 10, 30, 20, 0, 0))  # 周五夜间
        assert weekend["tangbei"][0] == 900
        assert night["tangbei"][0] == 900
        workday = _resolve(["tangbei"])
        assert workday["tangbei"][0] == 420

    def test_notify_override(self) -> None:
        """通知对象缺省本人, 配置则替代。"""
        rules = [
            {
                "name": "转接客服",
                "staff_wx_ids": ["luyu"],
                "threshold_seconds": 300,
                "notify_wx_ids": ["kefu1", "kefu2"],
            }
        ]
        tiers = _resolve(["luyu"], rules=rules)
        assert tiers["luyu"][2] == ["kefu1", "kefu2"]
        assert _resolve(["luyu"])["luyu"][2] is None

    def test_min_tier_wins_per_person(self) -> None:
        """同人多规则取最小阈值。"""
        assert _resolve(["luyu"], room_name="VIP大客户群")["luyu"][0] == 180


class TestMinThreshold:
    """扫描窗口取最小档。"""

    def test_min_ms(self) -> None:
        tiers = _resolve(["luyu", "zhangzhigao"])
        assert min_threshold_ms(tiers, 900) == 300000

    def test_empty_uses_default(self) -> None:
        assert min_threshold_ms({}, 900) == 900000


class TestWhitelist:
    """结束语白名单。"""

    def test_preset_words(self) -> None:
        for word in ("好的", "嗯嗯", "OK", "ok", "收到", "谢谢"):
            assert is_whitelisted(word, None) is True

    def test_non_whitelist_content(self) -> None:
        assert is_whitelisted("订单什么时候能到？", None) is False
        assert is_whitelisted("好的，另外问下发票", None) is False  # 预置为完全匹配口径

    def test_custom_contains_and_exact(self) -> None:
        custom = [{"word": "收到", "mode": "exact"}, {"word": "发票", "mode": "contains"}]
        assert is_whitelisted("收到", custom) is True
        assert is_whitelisted("收到谢谢", custom) is False  # exact 不命中
        assert is_whitelisted("请开发票给我", custom) is True  # contains 命中
