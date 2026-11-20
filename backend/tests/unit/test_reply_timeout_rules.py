#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_reply_timeout_rules.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时规则引擎单测 — 分人分档 / 范围绑定（关键词多选 ∪ 群负责人）/ 时段 / 通知对象 / 默认回落 / 白名单
#        / 日报生效阈值同源解析（spec: reply-timeout-rules「超时判定」「范围命中判定」「结束语白名单」；
#        spec: chat-reply-timeout-metric「超时阈值与超时提醒同源配置」）

from datetime import datetime
from typing import Any, Dict, List

from app.services.reply_timeout_rules import (
    is_whitelisted,
    min_threshold_ms,
    resolve_report_threshold_seconds,
    resolve_tiers,
)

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


class TestResolveReportThreshold:
    """日报生效阈值解析（spec: chat-reply-timeout-metric「超时阈值与超时提醒同源配置」）。"""

    @staticmethod
    def _resolve_report(
        bound: List[str],
        judge_wx_id: Any,
        room_name: str = "普通群",
        rules: Any = None,
        at: datetime = NOW,
    ) -> int:
        return resolve_report_threshold_seconds(
            room_name, bound, rules if rules is not None else RULES, at, 900, judge_wx_id
        )

    def test_answered_takes_responder_tier(self) -> None:
        """已回复事件按实际回复人档位判定：陆羽 300、张志高 600。"""
        assert self._resolve_report(["luyu", "zhangzhigao"], "luyu") == 300
        assert self._resolve_report(["luyu", "zhangzhigao"], "zhangzhigao") == 600

    def test_unanswered_takes_min_tier(self) -> None:
        """未回复事件（judge=None）取绑定集合最小档：min(300, 600)=300。"""
        assert self._resolve_report(["luyu", "zhangzhigao"], None) == 300

    def test_sole_owner_tier_equals_min(self) -> None:
        """独占群绑定恰 1 人：最小档即该人档位。"""
        assert self._resolve_report(["zhangzhigao"], None) == 600

    def test_unknown_judge_falls_to_min_tier(self) -> None:
        """judge 未命中绑定集（异常数据兜底）取最小档。"""
        assert self._resolve_report(["luyu", "zhangzhigao"], "wx_stranger") == 300

    def test_unbound_room_falls_back_default(self) -> None:
        """未绑定群回落全局默认 900。"""
        assert self._resolve_report([], "luyu") == 900
        assert self._resolve_report([], None) == 900

    def test_schedule_anchored_at_question_time(self) -> None:
        """生效时段按问题时间锚定：工作日 10:00 命中 420 档，夜间回落 900。"""
        assert self._resolve_report(["tangbei"], "tangbei", at=datetime(2026, 10, 30, 10, 0, 0)) == 420
        assert self._resolve_report(["tangbei"], "tangbei", at=datetime(2026, 10, 30, 20, 0, 0)) == 900

    def test_cross_midnight_window_tail_hits(self) -> None:
        """跨零点时段尾段命中：周五 18:30-09:00 窗口覆盖周六 08:00 的问题。"""
        rules = [
            {
                "name": "夜班档",
                "staff_wx_ids": ["a"],
                "threshold_seconds": 300,
                "schedule": {"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"},
            }
        ]
        at_tail = datetime.fromisoformat("2026-11-14T08:00:00+08:00")  # 周六清晨（周五窗口跨来）
        at_day = datetime.fromisoformat("2026-11-14T10:00:00+08:00")  # 周六白天（窗口已结束）
        assert self._resolve_report(["a"], "a", rules=rules, at=at_tail) == 300
        assert self._resolve_report(["a"], "a", rules=rules, at=at_day) == 900

    def test_duty_rule_excluded(self) -> None:
        """值班规则不参与日报判定：更低阈值的 duty 规则不拉低档位。"""
        rules = [
            {"type": "duty", "name": "值班", "threshold_seconds": 60, "notify_wx_ids": ["a"]},
            {"name": "普通档", "staff_wx_ids": ["a"], "threshold_seconds": 600},
        ]
        assert self._resolve_report(["a"], "a", rules=rules) == 600
        assert self._resolve_report(["a"], None, rules=rules) == 600

    def test_invalid_threshold_falls_back_default(self) -> None:
        """非法阈值规则跳过，已回复/未回复均回落全局默认 900。"""
        rules = [{"name": "坏规则", "staff_wx_ids": ["a"], "threshold_seconds": "300"}]
        assert self._resolve_report(["a"], "a", rules=rules) == 900
        assert self._resolve_report(["a"], None, rules=rules) == 900

    def test_no_rule_uses_default_per_person(self) -> None:
        """无规则命中：各绑定人均为默认档。"""
        assert self._resolve_report(["nobody"], "nobody") == 900
        assert self._resolve_report(["nobody"], None) == 900


class TestScopeHit:
    """范围命中判定（spec: reply-timeout-rules「范围命中判定」）：关键词多选 ∪ 群负责人。"""

    def test_multi_keywords_any_hit(self) -> None:
        """多关键词任一群名包含即命中：央厨/生鲜命中, 门店群不命中。"""
        rules = [
            {"name": "多关键词", "staff_wx_ids": ["a"], "threshold_seconds": 300, "room_keywords": ["央厨", "生鲜"]}
        ]
        assert _resolve(["a"], room_name="央厨-1号群", rules=rules)["a"][0] == 300
        assert _resolve(["a"], room_name="生鲜直营群", rules=rules)["a"][0] == 300
        assert _resolve(["a"], room_name="门店售后期群", rules=rules)["a"] == (900, "默认", None)

    def test_owner_scope_hits_all_bound_rooms(self) -> None:
        """负责人名下群全部命中（无论群名）：张三绑定的两群命中, 未绑定群不命中。"""
        rules = [{"name": "张三名下", "staff_wx_ids": ["a"], "threshold_seconds": 300, "owner_wx_ids": ["zhang"]}]
        assert _resolve(["a", "zhang"], room_name="门店售后期群", rules=rules)["a"][0] == 300
        assert _resolve(["a", "zhang"], room_name="物流协调群", rules=rules)["a"][0] == 300
        assert _resolve(["a", "li"], room_name="物流协调群", rules=rules)["a"] == (900, "默认", None)

    def test_keywords_union_owners(self) -> None:
        """关键词 ∪ 负责人并集：央厨群命中, 李四绑定的非央厨群也命中, 其余不命中。"""
        rules = [
            {
                "name": "并集",
                "staff_wx_ids": ["a"],
                "threshold_seconds": 300,
                "room_keywords": ["央厨"],
                "owner_wx_ids": ["li"],
            }
        ]
        assert _resolve(["a"], room_name="央厨-1号群", rules=rules)["a"][0] == 300
        assert _resolve(["a", "li"], room_name="物流协调群", rules=rules)["a"][0] == 300
        assert _resolve(["a"], room_name="物流协调群", rules=rules)["a"] == (900, "默认", None)

    def test_empty_scope_hits_all_rooms(self) -> None:
        """关键词与负责人均缺省 = 全部群（旧口径兼容）。"""
        rules = [
            {"name": "全群", "staff_wx_ids": ["a"], "threshold_seconds": 300, "room_keywords": [], "owner_wx_ids": []}
        ]
        assert _resolve(["a"], room_name="任意群", rules=rules)["a"][0] == 300

    def test_legacy_single_keyword_compat(self) -> None:
        """旧单值 room_keyword 按 [room_keyword] 解析（读兼容）。"""
        rules = [{"name": "旧格式", "staff_wx_ids": ["a"], "threshold_seconds": 300, "room_keyword": "央厨"}]
        assert _resolve(["a"], room_name="央厨-1号群", rules=rules)["a"][0] == 300
        assert _resolve(["a"], room_name="生鲜群", rules=rules)["a"] == (900, "默认", None)

    def test_keywords_merged_with_legacy(self) -> None:
        """room_keywords 与旧 room_keyword 并存时合并（保存归一前的中间态兼容）。"""
        rules = [
            {
                "name": "合并",
                "staff_wx_ids": ["a"],
                "threshold_seconds": 300,
                "room_keywords": ["生鲜"],
                "room_keyword": "央厨",
            }
        ]
        assert _resolve(["a"], room_name="央厨-1号群", rules=rules)["a"][0] == 300
        assert _resolve(["a"], room_name="生鲜群", rules=rules)["a"][0] == 300

    def test_duty_owner_scope_requires_binding(self) -> None:
        """值班规则负责人范围：未绑定群不因负责人命中, 关键词命中不受影响。"""
        from app.services.reply_timeout_rules import resolve_duty

        rules = [
            {
                "type": "duty",
                "name": "张三值班",
                "threshold_seconds": 300,
                "owner_wx_ids": ["zhang"],
                "notify_wx_ids": ["d"],
            },
            {
                "type": "duty",
                "name": "央厨值班",
                "threshold_seconds": 300,
                "room_keywords": ["央厨"],
                "notify_wx_ids": ["d"],
            },
        ]
        assert resolve_duty("物流协调群", ["zhang"], rules, NOW) == [(300, "张三值班", ["d"])]
        assert resolve_duty("物流协调群", [], rules, NOW) == []  # 未绑定群无负责人命中
        assert resolve_duty("央厨-1号群", [], rules, NOW) == [(300, "央厨值班", ["d"])]  # 关键词仍命中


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


class TestScheduleWindow:
    """生效时段判定（spec: reply-timeout-duty-rule「生效时段判定」）：北京时间 / 跨零点 / 星期按起始日。"""

    @staticmethod
    def _rule(schedule):
        return {"name": "R", "staff_wx_ids": ["a"], "threshold_seconds": 300, "schedule": schedule}

    @staticmethod
    def _at(iso: str) -> datetime:
        return datetime.fromisoformat(iso)

    def test_cross_midnight_window_hits(self) -> None:
        """周一~周五 18:30-09:00：周五晚与周六清晨（周五窗口尾段）均命中。"""
        rule = self._rule({"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"})
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(rule, self._at("2026-11-13T20:00:00+08:00")) is True  # 周五晚
        assert _in_schedule(rule, self._at("2026-11-14T08:00:00+08:00")) is True  # 周六清晨（周五窗口跨来）

    def test_cross_midnight_window_misses(self) -> None:
        """周六 10:00（周五窗口已结束且周六非起始日）与工作日午间不命中。"""
        rule = self._rule({"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"})
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(rule, self._at("2026-11-14T10:00:00+08:00")) is False  # 周六白天
        assert _in_schedule(rule, self._at("2026-11-13T12:00:00+08:00")) is False  # 周五午间

    def test_weekend_all_day_rule(self) -> None:
        """周末 00:00-23:59 全天规则：周六/周日全天命中, 工作日不命中。"""
        rule = self._rule({"weekdays": [6, 7], "start": "00:00", "end": "23:59"})
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(rule, self._at("2026-11-14T10:00:00+08:00")) is True  # 周六
        assert _in_schedule(rule, self._at("2026-11-15T23:00:00+08:00")) is True  # 周日
        assert _in_schedule(rule, self._at("2026-11-16T10:00:00+08:00")) is False  # 周一

    def test_utc_input_equivalent(self) -> None:
        """UTC 入参与北京入参等价：北京时间 20:00 = UTC 12:00, 判定一致。"""
        rule = self._rule({"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"})
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(rule, self._at("2026-11-13T12:00:00+00:00")) is True  # UTC=北京 20:00

    def test_no_schedule_always_active(self) -> None:
        """无 schedule 字段全天候生效。"""
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(self._rule(None), self._at("2026-11-14T03:00:00+08:00")) is True

    def test_boundary_minutes_inclusive(self) -> None:
        """闭区间边界：18:30 与 09:00 当分钟命中。"""
        rule = self._rule({"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"})
        from app.services.reply_timeout_rules import _in_schedule

        assert _in_schedule(rule, self._at("2026-11-13T18:30:00+08:00")) is True
        assert _in_schedule(rule, self._at("2026-11-14T09:00:00+08:00")) is True


class TestResolveDuty:
    """值班规则解析（spec: reply-timeout-duty-rule「值班规则判定」）。"""

    NOW = datetime.fromisoformat("2026-11-13T20:00:00+08:00")  # 周五晚（下班窗口内）

    def test_resolve_duty_filters(self) -> None:
        """type/关键词/时段/值班对象四重过滤。"""
        from app.services.reply_timeout_rules import resolve_duty

        rules = [
            {"name": "普通", "staff_wx_ids": ["a"], "threshold_seconds": 300},  # 非 duty 跳过
            {
                "type": "duty",
                "name": "关键词不中",
                "threshold_seconds": 300,
                "room_keyword": "VIP",
                "notify_wx_ids": ["d"],
            },
            {
                "type": "duty",
                "name": "时段外",
                "threshold_seconds": 300,
                "schedule": {"weekdays": [1, 2], "start": "18:00", "end": "22:00"},
                "notify_wx_ids": ["d"],
            },
            {"type": "duty", "name": "对象空", "threshold_seconds": 300, "notify_wx_ids": []},
            {
                "type": "duty",
                "name": "命中",
                "threshold_seconds": 1200,
                "schedule": {"weekdays": [1, 2, 3, 4, 5], "start": "18:30", "end": "09:00"},
                "notify_wx_ids": ["duty_a", "duty_b"],
            },
        ]
        duty = resolve_duty("客户群A", ["zhang"], rules, self.NOW)
        assert duty == [(1200, "命中", ["duty_a", "duty_b"])]

    def test_resolve_tiers_skips_duty_rules(self) -> None:
        """值班规则不参与绑定人档位解析（旧口径回归保护）。"""
        from app.services.reply_timeout_rules import resolve_tiers

        rules = [
            {"type": "duty", "name": "值班", "threshold_seconds": 60, "notify_wx_ids": ["a"]},  # 阈值更低也不参与
            {"name": "普通", "staff_wx_ids": ["a"], "threshold_seconds": 600},
        ]
        tiers = resolve_tiers("群", ["a"], rules, self.NOW, 900)
        assert tiers["a"] == (600, "普通", None)

    def test_legacy_rule_without_type_is_normal(self) -> None:
        """旧规则无 type 字段按普通规则解析（兼容）。"""
        from app.services.reply_timeout_rules import resolve_tiers

        rules = [{"name": "旧", "staff_wx_ids": ["a"], "threshold_seconds": 300}]
        tiers = resolve_tiers("群", ["a"], rules, self.NOW, 900)
        assert tiers["a"][0] == 300
