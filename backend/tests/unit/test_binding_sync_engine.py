#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_sync_engine.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 绑定同步规则引擎单测 — 推断纯函数 / 归一化 / 未知代号探测 / 自定义规则覆盖
#        （spec: binding-sync「推断规则可配置」）

from typing import Any, Dict, List

from app.services.binding_sync import DEFAULT_RULES, detect_unknown_codes, infer_binding


def _infer(name: str, rules: List[Dict[str, Any]] = None):
    return infer_binding(name, rules if rules is not None else DEFAULT_RULES)


class TestInferPrefix:
    """多前缀（含变体）→ 新架构 5 人组。"""

    def test_prefix_variants_match_five(self) -> None:
        for name in (
            "【央厨】上海奉之泰&观麦",
            "🌟【央厨】群",
            "【新架构.丹】山东群",
            "【观麦轻巧×万州】对接群",
            "【新架构】四川陆鼎记",
        ):
            got = _infer(name)
            assert got is not None, name
            assert got.staff_wx_ids == ["TianYi", "linyanchan", "tanzhengrong", "zhibanjingli", "zouye"]
            assert got.rule_desc.startswith("prefix:")

    def test_prefix_priority_over_code(self) -> None:
        """前缀优先：前缀群内即使有括号代号也按前缀 5 人组。"""
        got = _infer("【央厨】某某（梅）群")
        assert got is not None and got.rule_desc.startswith("prefix:")


class TestInferContains:
    """AI录单包含规则。"""

    def test_ai_ludan_variants(self) -> None:
        cases = {
            "【🌟AI录单*希】无锡腾之锋生鲜": "LiXiXi",
            "【AI录单*飞】乐颐食品": "lincanfei",
            "【AI录单*杰】昆明全七商贸": "shezhuojie",
            "【AI录单x林】测试群": "linyanchan",
        }
        for name, wx in cases.items():
            got = _infer(name)
            assert got is not None and got.staff_wx_ids == [wx], name


class TestInferCode:
    """括号代号（全/半角、cX 前缀、多括号取首个命中）。"""

    def test_handover_rename_flips_inference(self) -> None:
        """交接改名：贝 → 高 推断翻转（事故场景）。"""
        before = _infer("Z（贝）天津市鲜速达&观麦实施")
        after = _infer("🌟1Z（高）天津市鲜速达&观麦实施")
        assert before.staff_wx_ids == ["tangbei"]
        assert after.staff_wx_ids == ["zhangzhigao"]

    def test_halfwidth_and_c_prefix_normalized(self) -> None:
        assert _infer("🌟1F(陆)梧州市雄峰&观麦").staff_wx_ids == ["LuYu"]
        assert _infer("（c曹）云南良禾&观麦VIP").staff_wx_ids == ["caodan"]

    def test_multiple_parens_first_hit_wins(self) -> None:
        """多括号按顺序取首个命中（业务括号如（分仓）自动跳过）。"""
        got = _infer("F(彭)杭州萧海农业（分仓）&观麦")
        assert got is not None and got.staff_wx_ids == ["pengli"]


class TestInferNoMatch:
    """未知代号/无代号不出手。"""

    def test_unknown_code_returns_none(self) -> None:
        assert _infer("（刘）佛山南海拾力挑食&观麦实施") is None

    def test_no_code_returns_none(self) -> None:
        assert _infer("七条渔-广州分仓&观麦") is None

    def test_idempotent(self) -> None:
        assert _infer("🌟1Z（高）天津群") == _infer("🌟1Z（高）天津群")


class TestCustomRules:
    """自定义规则集覆盖默认（新人代号）。"""

    def test_custom_rule_overrides(self) -> None:
        rules = [
            {"type": "code", "pattern": "刘", "staff": ["liulei_new"]},
            {"type": "code", "pattern": "高", "staff": ["zhangzhigao"]},
        ]
        got = _infer("（刘）某群", rules)
        assert got is not None and got.staff_wx_ids == ["liulei_new"]

    def test_multi_staff_rule(self) -> None:
        """多人共担规则。"""
        rules = [{"type": "code", "pattern": "全", "staff": ["a", "c", "b"]}]
        got = _infer("CZ(全）四川典筱教育&观麦", rules)
        assert got is not None and got.staff_wx_ids == ["a", "b", "c"]


class TestDetectUnknown:
    """未知代号探测（摘要/补规则线索）。"""

    def test_unknown_codes_collected(self) -> None:
        assert detect_unknown_codes("（刘）信阳申百&观麦实施", DEFAULT_RULES) == ["刘"]
        assert detect_unknown_codes("（王）东莞群（分仓）", DEFAULT_RULES) == ["王"]

    def test_known_and_noise_not_collected(self) -> None:
        assert detect_unknown_codes("🌟1Z（高）天津群", DEFAULT_RULES) == []
        # 三字括号内容（地名等）不计为代号候选
        assert detect_unknown_codes("易达厨汇（成都）商贸&观麦VIP", DEFAULT_RULES) == []
