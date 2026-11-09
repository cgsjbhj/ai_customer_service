#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_minutes_parser.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 纪要标记识别与分节解析单测 — 样例取自真实实施/回访纪要全文（spec: report-minutes）

from app.services.minutes_parser import (
    MINUTES_TYPE_IMPLEMENTATION,
    MINUTES_TYPE_VISIT,
    detect_minutes,
    split_sections,
)

# 真实实施纪要样例（用户提供，2026-10-27 太原嘉多悦）
_IMPL_SAMPLE = """
一、基本信息
客户名：太原嘉多悦
实施时间：2026年10月27日   第一天
培训部门/人员：仓库、业务、财务部门

二、今日重点工作内容
1、项目启动会，了解公司目前业务模式情况及对应人员配置，系统要求实现效果及目前涉及板块操作。
2、系统初始化配置培训及资料整改：初始化基础资料搭建板块环节培训，商户信息修改，商品库及对应按框售卖销售规格新建换算。
3、完整业务流程培训：多渠道订单录入（小程序链接、后台新建订单、补录订单）、采购任务下发、采购入库两种操作模式、分拣。

三、客户问题及方案
1、问题1：周转物（筐子）货款与订单货款需要合并结算，且当前未启用分拣硬件、司机APP，无法走系统自动借出归还流程。
方案：货款、筐子款两套账分开管理；系统手动新建周转物借出、归还记录，通过周转物报表统计客户未归还筐子数量及货值。
2、问题2：生鲜过磅重量浮动，客户下单数量和实际分拣称重数量不一致。
方案：下单数量保留原始客户需求，分拣完成后后台修改订单实际出库数量，以出库数量作为结算依据。

四、明日计划/需要提前安排事项
1、完成系统历史测试数据清理，录入正式业务基础数据，核对商品库、报价单、商户、供应商信息。
2、实操跑通完整业务流程：下单‑采购‑入库‑分拣改量‑打印送货单‑出库‑盘点‑财务结算全流程演练。
3、执行期初盘点，录入期初库存；开启手工账与系统账双账并行模式。
"""

# 真实回访纪要样例（用户提供，海南鸿骏食品）
_VISIT_SAMPLE = """
一、基本信息
1、客户名：海南鸿骏食品有限公司
2、回访时长：8小时
3、回访对象：杜总/13976999974/老板

二、今日工作
1.称重入库 分拣复秤数据无法自动进系统，需人工拍照上传钉钉再导出，文员统计录入工作量大、重复劳动多。
客户希望复秤数据自动上传系统；
方案：分析实际操作方式，适用量大的话转需求
2.检测报告存档与二维码时效 学校要求每批货随附检测报告并留存至少3个月，但配送单二维码有时效限制。
方案：后台可调整二维码有效期，但需考虑存储扩容成本
"""


class TestDetectMinutes:
    def test_impl_marker(self) -> None:
        result = detect_minutes("【##实施纪要##】" + _IMPL_SAMPLE)
        assert result is not None
        minutes_type, body = result
        assert minutes_type == MINUTES_TYPE_IMPLEMENTATION
        assert body.startswith("一、基本信息")

    def test_visit_marker(self) -> None:
        result = detect_minutes("【##回访纪要##】" + _VISIT_SAMPLE)
        assert result is not None
        assert result[0] == MINUTES_TYPE_VISIT

    def test_single_hash_variant(self) -> None:
        """变体标记【#回访纪要#】同样识别。"""
        result = detect_minutes("【#回访纪要#】" + _VISIT_SAMPLE)
        assert result is not None and result[0] == MINUTES_TYPE_VISIT

    def test_canonical_without_brackets(self) -> None:
        """标准口径 #实施纪要# / #回访纪要#（无【】括号）识别。"""
        result = detect_minutes("#实施纪要#" + _IMPL_SAMPLE)
        assert result is not None
        assert result[0] == MINUTES_TYPE_IMPLEMENTATION
        assert result[1].startswith("一、基本信息")

    def test_double_hash_without_brackets(self) -> None:
        """无括号 ## 变体（生产实证：汪洋 ##回访纪要##）识别。"""
        result = detect_minutes("##回访纪要##\n一、基本信息\n1、客户名：成都吉蓉老兵餐饮")
        assert result is not None and result[0] == MINUTES_TYPE_VISIT
        assert result[1].startswith("一、基本信息")

    def test_space_between_hashes_variant(self) -> None:
        """## 误敲为 # #（生产实证：张嘟 【##实施纪要# #】）识别。"""
        result = detect_minutes("【##实施纪要# #】\n基本信息\n客户名：高新区富德食品")
        assert result is not None and result[0] == MINUTES_TYPE_IMPLEMENTATION
        assert result[1].startswith("基本信息")

    def test_mixed_hash_counts(self) -> None:
        """两侧各自 #/## 可混用。"""
        result = detect_minutes("##实施纪要#" + _IMPL_SAMPLE)
        assert result is not None and result[0] == MINUTES_TYPE_IMPLEMENTATION
        result2 = detect_minutes("#回访纪要##" + _VISIT_SAMPLE)
        assert result2 is not None and result2[0] == MINUTES_TYPE_VISIT

    def test_space_between_hash_and_word_not_matched(self) -> None:
        """# 与词之间的空白不在宽容范围，不识别。"""
        assert detect_minutes("# 实施纪要 #\n一、基本信息") is None

    def test_marker_must_be_at_line_start(self) -> None:
        """标记不在行首（如引用他人纪要）不识别。"""
        assert detect_minutes("收到，补充：【##实施纪要##】" + _IMPL_SAMPLE) is None

    def test_non_minutes_and_empty(self) -> None:
        assert detect_minutes("今日营业额 12000") is None
        assert detect_minutes("") is None

    def test_nfkc_normalization(self) -> None:
        """全角＃/空白经 NFKC 归一后仍可识别。"""
        result = detect_minutes("　【##实施纪要##】\n一、基本信息\n客户名：X")
        assert result is not None


class TestSplitSections:
    def test_impl_four_sections(self) -> None:
        sections = split_sections(_IMPL_SAMPLE)
        assert "太原嘉多悦" in sections["base_info"]
        assert "项目启动会" in sections["today_work"]
        assert "周转物" in sections["issues"]
        assert "期初盘点" in sections["tomorrow_plan"]
        # 逐字摘录：原文保留不改写
        assert "2026年10月27日" in sections["base_info"]

    def test_visit_two_sections(self) -> None:
        """回访纪要通常仅前两节，后两节为空串。"""
        sections = split_sections(_VISIT_SAMPLE)
        assert "海南鸿骏食品有限公司" in sections["base_info"]
        assert "复秤数据" in sections["today_work"]
        assert sections["issues"] == ""
        assert sections["tomorrow_plan"] == ""

    def test_no_section_headers_fallback(self) -> None:
        """无任何节标题：整段原文兜底入今日工作，不丢条目。"""
        sections = split_sections("客户今天反馈了一个紧急问题，已现场处理完毕。")
        assert sections["today_work"] == "客户今天反馈了一个紧急问题，已现场处理完毕。"
        assert sections["base_info"] == ""
