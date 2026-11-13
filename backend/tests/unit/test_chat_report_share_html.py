#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_report_share_html.py
# @Author: 万思磊
# @Date: 2026/8/26
# @Desc: 分享页 HTML 渲染单测 — 九模块渲染、空模块省略、头部对齐页面、XSS 转义、自包含单文件

import copy
from typing import Any, Dict, List

from app.services.chat_report_share_html import render_share_html


def _full_context() -> Dict[str, Any]:
    """构造九模块齐备的分享上下文。"""
    return {
        "report_date": "2026-08-24",
        "slot_label": "白天 (09:00-18:30)",
        "modules": {
            "overview": {
                "total_turns": 120,
                "avg_reply_seconds": 145.6,
                "answered_count": 100,
                "timeout_count": 12,
                "timeout_rate": 0.12,
                "unanswered_count": 8,
                "customer_count": 30,
                "staff_count": 6,
                "buckets": {
                    "under_1": 40,
                    "1_5": 30,
                    "5_15": 20,
                    "15_30": 8,
                    "over_30": 2,
                    "unanswered": 8,
                },
            },
            "timeout": {
                "items": [
                    {
                        "roomid": "r1",
                        "room_name": "观麦1群",
                        "customer_wx_user_id": "c1",
                        "customer_name": "张三",
                        "question_content": "怎么下单",
                        "question_msgtime": 1756080000000,
                        "reply_duration_seconds": 960,
                        "responder_type": 2,
                        "staff_name": "李四",
                        "is_timeout": True,
                    },
                    {
                        "roomid": "r2",
                        "room_name": "观麦2群",
                        "customer_wx_user_id": "c2",
                        "customer_name": None,
                        "question_content": None,
                        "question_msgtime": None,
                        "reply_duration_seconds": None,
                        "responder_type": None,
                        "staff_name": None,
                        "is_timeout": None,
                    },
                    {
                        "roomid": "r3",
                        "room_name": "观麦3群",
                        "customer_wx_user_id": "c3",
                        "customer_name": "王二",
                        "question_content": "退款流程",
                        "question_msgtime": 1756080600000,
                        "reply_duration_seconds": 200,
                        "responder_type": 1,
                        "staff_name": None,
                        "is_timeout": False,
                    },
                ],
                "total": 3,
                "truncated": False,
            },
            "staff": {
                "exclusive": {
                    "coverage": {
                        "total_event_count": 80,
                        "answered_count": 70,
                        "miss_count": 5,
                        "bot_event_count": 6,
                        "unmatched_staff_event_count": 2,
                    },
                    "departments": [
                        {
                            "department_id": 1,
                            "department_name": "客服一部",
                            "staffs": [
                                {
                                    "staff_id": 11,
                                    "staff_name": "王五",
                                    "responder_wx_user_id": None,
                                    "replied_room_count": 9,
                                    "message_count": 50,
                                    "avg_reply_seconds": 120,
                                    "median_reply_seconds": 90,
                                    "p90_reply_seconds": 600,
                                    "timeout_count": 2,
                                    "timeout_rate": 0.05,
                                    "miss_count": 1,
                                    "reply_time_buckets": {
                                        "under_5": 20,
                                        "5_10": 10,
                                        "10_15": 5,
                                        "15_30": 3,
                                        "over_30": 1,
                                    },
                                }
                            ],
                        }
                    ],
                    "unassigned_department_staffs": [],
                },
                "shared": {
                    "team": {
                        "first_response_p50_seconds": 100,
                        "first_response_p90_seconds": 900,
                        "team_miss_count": 3,
                        "team_miss_rate": 0.04,
                    },
                    "individual_contrib": [
                        {
                            "staff_id": 21,
                            "staff_name": "赵六",
                            "responder_wx_user_id": None,
                            "replied_room_count": 4,
                            "first_response_count": 15,
                            "message_count": 30,
                            "avg_reply_seconds": 80,
                            "p90_reply_seconds": 400,
                            "timeout_count": 1,
                            "timeout_rate": 0.03,
                            "reply_time_buckets": {"under_5": 12, "5_10": 3},
                        }
                    ],
                },
                "unmatched_responders": [
                    {
                        "responder_wx_user_id": "wx_999",
                        "replied_room_count": 2,
                        "reply_count": 5,
                        "message_count": 9,
                    }
                ],
            },
            "group_reply": [
                {
                    "responder_wx_user_id": "wx_001",
                    "staff_name": "王五",
                    "department_id": 201,
                    "department_name": "交付服务组",
                    "replied_room_count": 9,
                    "message_count": 50,
                },
                {
                    "responder_wx_user_id": "wx_002",
                    "staff_name": "赵六",
                    "department_id": 101,
                    "department_name": "售后技术支持组",
                    "replied_room_count": 5,
                    "message_count": 20,
                },
                {
                    "responder_wx_user_id": "wx_777",
                    "staff_name": "-",
                    "replied_room_count": 2,
                    "message_count": 6,
                },
            ],
            "behavior": {
                "customer_message_count": 300,
                "at_service_count": 12,
                "customer_active_layers": {"active": 5, "regular": 10, "lurker": 15},
                "slot_distribution": {
                    "morning": {"count": 100, "percent": 33},
                    "evening": {"count": 200, "percent": 67},
                },
            },
            "requirement": {
                "groups": [
                    {
                        "group_name": "AI组",
                        "items": [
                            {
                                "issue_summary": "下单后状态不自动跳转「配送中」导致分拣漏单（多客户高频）",
                                "requirement": "订单保存/补录后按规则自动流转至「配送中」",
                                "priority": "P1",
                                "module": "订单",
                                "customers": [
                                    {
                                        "customer_wx_user_id": "c1",
                                        "customer_name": "张三",
                                        "roomid": "r1",
                                        "room_name": "观麦1群",
                                    },
                                    {
                                        "customer_wx_user_id": "c2",
                                        "customer_name": "李四",
                                        "roomid": "r2",
                                        "room_name": "观麦2群",
                                    },
                                ],
                            },
                            {
                                "issue_summary": "采购单全选仅能打印当前页",
                                "requirement": "采购单批量打印支持整单全选",
                                "priority": "P2",
                                "module": "采购",
                                "customers": [
                                    {
                                        "customer_wx_user_id": "c3",
                                        "customer_name": "王二",
                                        "roomid": "r3",
                                        "room_name": "观麦3群",
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "group_name": "交付组",
                        "items": [
                            {
                                "issue_summary": "分拣单打印字体过小，客户反馈看不清",
                                "requirement": "分拣单打印支持字号配置",
                                "priority": "P3",
                                "module": "分拣",
                                "customers": [
                                    {
                                        "customer_wx_user_id": "c1",
                                        "customer_name": "张三",
                                        "roomid": "r1",
                                        "room_name": "观麦1群",
                                    }
                                ],
                            }
                        ],
                    },
                ],
                "summary": {"group_count": 2, "item_count": 3, "p1_count": 1, "customer_count": 3},
            },
            "demand": {
                "groups": [
                    {
                        "group_name": "AI组",
                        "items": [
                            {
                                "category": "consultation",
                                "category_label": "咨询",
                                "title": "咨询物流进度",
                                "detail": "客户催问发货时间",
                                "customer_name": "张三",
                                "roomid": "r1",
                                "room_name": "观麦1群",
                                "owner_group": "AI组",
                                "evidence_message_ids": ["m1"],
                            }
                        ],
                    },
                    {
                        "group_name": "未绑定",
                        "items": [
                            {
                                "category": "complaint",
                                "category_label": "投诉",
                                "title": "投诉处理慢",
                                "detail": "多次催促未解决",
                                "customer_name": "王二",
                                "roomid": "r9",
                                "room_name": "观麦9群",
                                "owner_group": "未绑定",
                                "evidence_message_ids": ["m2"],
                            }
                        ],
                    },
                ],
                "topics": [{"topic": "物流进度", "count": 5, "sample_question": "什么时候发货"}],
                "top_questions": [{"question": "退款什么时候到账", "count": 3}],
                "summary": {
                    "group_count": 2,
                    "item_count": 2,
                    "category_counts": {"咨询": 1, "投诉": 1},
                    "unbound_count": 1,
                },
            },
            "service": {
                "resolution_rate": 0.85,
                "closed_loop_count": 60,
                "unresolved_count": 10,
                "script_shortcomings": ["开头语缺少问候"],
                "issues": [
                    {
                        "category": "unresolved",
                        "description": "问题未闭环",
                        "staff_name": "王五",
                    }
                ],
            },
            "product": {
                "items": [
                    {
                        "kind": "product_pain",
                        "title": "批量导入慢",
                        "detail": "建议优化",
                        "severity": "medium",
                        "customer_name": "李四",
                        "customer_wx_user_id": "c2",
                        "roomid": "r2",
                        "room_name": "观麦2群",
                    }
                ]
            },
            "volume": [{"customer_wx_user_id": "c1", "customer_name": "张三", "turn_count": 18}],
            "minutes": _minutes_payload(),
        },
    }


def _minutes_payload() -> Dict[str, Any]:
    """构造纪要栏目 payload（一组一成员：实施含五段点评+重复合并标注、回访无点评）。"""
    return {
        "stats": {
            "impl_count": 1,
            "visit_count": 1,
            "member_count": 1,
            "zero_submission_members": [
                {"group_id": 1, "group_name": "实施一组", "staff_name": "李四", "wx_user_id": "wx_lisi"}
            ],
        },
        "groups": [
            {
                "group_id": 1,
                "group_name": "实施一组",
                "members": [
                    {
                        "staff_name": "孟然",
                        "wx_user_id": "wx_member",
                        "items": [
                            {
                                "type": "implementation",
                                "type_label": "实施纪要",
                                "source": "wecom_group",
                                "base_info": "客户名：太原嘉多悦\n实施时间：2026年10月27日   第一天",
                                "today_work": "项目启动会；系统初始化配置培训",
                                "issues": "周转物货款合并结算问题",
                                "tomorrow_plan": "录入正式业务基础数据",
                                "comment": {
                                    "msgid": "m1",
                                    "problem_solution": "筐子款与货款两套账分开管理",
                                    "today_work": "完成启动会与初始化培训",
                                    "boss_view": "老板关注减员增效",
                                    "anomaly": "无",
                                    "tip": "跟进历史测试数据清理",
                                },
                                "room_name": "观麦实施服务群",
                                "msgtime": 1780000000000,
                                "staff_name": "孟然",
                                "dedup": True,
                            },
                            {
                                "type": "visit",
                                "type_label": "回访纪要",
                                "source": "wecom_group",
                                "base_info": "客户名：海南鸿骏食品有限公司",
                                "today_work": "称重入库复秤数据问题排查",
                                "issues": "",
                                "tomorrow_plan": "",
                                "comment": None,
                                "room_name": "观麦实施服务群",
                                "msgtime": 1780036000000,
                                "staff_name": "孟然",
                                "dedup": False,
                            },
                        ],
                    }
                ],
            }
        ],
    }


_SECTION_TITLES = [
    "一、一览图 KPI",
    "二、员工时效分布（独占 / 共享双轨）",
    "三、员工群回复统计（全群口径）",
    "四、超时会话清单（按超时阈值）",
    "五、行为数据",
    "六、需求分析清单",
    "七、诉求内容分析",
    "八、服务效果分析",
    "九、产品 / 活动问题",
    "十、客户咨询量 TOP",
    "十一、实施 / 回访纪要",
]


class TestRenderShareHtml:
    """render_share_html 渲染断言。"""

    def test_full_context_renders_all_sections(self):
        doc = render_share_html(_full_context())
        for title in _SECTION_TITLES:
            assert title in doc
        # 标题按注册表顺序出现（超时会话清单已后置到第四栏）
        indexes = [doc.index(title) for title in _SECTION_TITLES]
        assert indexes == sorted(indexes)
        # 关键内容透出
        assert "总回合数" in doc and "120" in doc
        assert "客服一部" in doc
        assert "wx_999" in doc
        assert "订单保存/补录后按规则自动流转至「配送中」" in doc
        assert "批量导入慢" in doc
        # 模块三按部门分表透出
        assert "交付服务组" in doc
        assert "售后技术支持组" in doc
        assert "未分配部门" in doc

    def test_left_nav_renders_all_section_items(self):
        # 左侧导航与渲染栏目一一对应，首项默认选中
        doc = render_share_html(_full_context())
        assert doc.count('class="nav-item') == len(_SECTION_TITLES)
        assert 'class="nav-item active" data-target="overview"' in doc
        assert 'data-target="requirement"' in doc
        # 诉求内容分析栏目恢复（2026-09 起与需求清单并存）
        assert 'data-target="demand"' in doc

    def test_header_matches_page_without_model_info(self):
        doc = render_share_html(_full_context())
        assert "聊天分析报告" in doc
        assert "2026-08-24" in doc
        assert "白天 (09:00-18:30)" in doc
        assert "模型" not in doc
        assert "提示词" not in doc

    def test_staff_section_omits_unassigned_department_staff(self):
        # 员工时效双轨不统计未分配部门员工：历史 JSON 残留数据也不再渲染
        context = _full_context()
        staff = context["modules"]["staff"]
        staff["exclusive"]["unassigned_department_staffs"] = [
            {
                "staff_id": 99,
                "staff_name": "无部门员工X",
                "responder_wx_user_id": "wx_x",
                "replied_room_count": 1,
                "message_count": 3,
                "avg_reply_seconds": 10,
                "median_reply_seconds": 10,
                "p90_reply_seconds": 10,
                "timeout_count": 0,
                "timeout_rate": 0.0,
                "miss_count": 0,
                "reply_time_buckets": {"under_5": 1},
            }
        ]
        doc = render_share_html(context)
        assert "未分配部门员工" not in doc
        assert "无部门员工X" not in doc
        # 有部门员工照常渲染
        assert "王五" in doc

    def test_self_contained_single_file(self):
        doc = render_share_html(_full_context())
        assert "<style>" in doc
        assert "<script>" in doc
        assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in doc
        assert 'charset="utf-8"' in doc
        assert "<title>聊天分析报告 2026-08-24" in doc

    def test_none_modules_are_omitted(self):
        context = _full_context()
        context["modules"] = dict.fromkeys(context["modules"])
        context["modules"]["overview"] = _full_context()["modules"]["overview"]
        doc = render_share_html(context)
        assert "一、一览图 KPI" in doc
        for title in _SECTION_TITLES[1:]:
            assert title not in doc

    def test_all_modules_empty_renders_placeholder(self):
        context = {"report_date": "2026-08-24", "slot_label": "白天", "modules": {}}
        doc = render_share_html(context)
        assert "暂无数据" in doc
        assert "一、一览图 KPI" not in doc

    def test_raw_html_escaped_against_xss(self):
        context = _full_context()
        context["modules"]["requirement"]["groups"][0]["items"][0]["issue_summary"] = "<script>alert(1)</script>"
        context["modules"]["requirement"]["groups"][0]["items"][0]["requirement"] = "<img src=x onerror=alert(2)>"
        doc = render_share_html(context)
        assert "<script>alert(1)</script>" not in doc
        assert "&lt;script&gt;" in doc
        assert "<img src=x onerror=alert(2)>" not in doc
        assert "&lt;img src=x onerror=alert(2)&gt;" in doc

    def test_duration_and_rate_formatting_align_with_page(self):
        doc = render_share_html(_full_context())
        assert "3分钟" in doc  # overview 平均回复 145.6s → 分钟粒度向上取整 → 3分钟
        assert "12%" in doc  # 超时率 0.12 → 12%
        assert "85%" in doc  # 服务效果解决率 0.85 → 85%

    def test_timeout_table_renders_unreplied_and_robot(self):
        doc = render_share_html(_full_context())
        assert "未回复" in doc  # 第二条未回复
        assert "机器人" in doc  # 第三条机器人回复
        assert "李四" in doc  # 第一条人工回复

    def test_truncated_hint_rendered(self):
        context = _full_context()
        context["modules"]["timeout"]["truncated"] = True
        context["modules"]["timeout"]["total"] = 1500
        doc = render_share_html(context)
        assert "共 1500 条" in doc
        assert "仅展示前 3 条" in doc

    def test_only_first_section_active_by_default(self):
        doc = render_share_html(_full_context())
        # 左侧导航布局：仅第一个栏目带 active（内容区单栏目可见，其余由 CSS 隐藏）
        assert doc.count('<section class="sec active"') == 1
        assert doc.count("<section ") == len(_SECTION_TITLES)
        first_sec = doc.index('<section class="sec active"')
        # 区块标题（跳过导航项中的同名文本，从区块起点向后搜索）
        assert doc.index("一、一览图 KPI", first_sec) > first_sec

    def test_first_non_empty_section_is_the_active_one(self):
        # 一览图为空时，第一个非空模块（员工时效分布）为默认选中栏目（编号连续重排为「一、」）
        context = _full_context()
        context["modules"]["overview"] = None
        doc = render_share_html(context)
        assert doc.count('<section class="sec active"') == 1
        first_sec = doc.index('<section class="sec active"')
        assert doc.index("一、员工时效分布（独占 / 共享双轨）", first_sec) > first_sec
        assert 'class="nav-item active" data-target="staff"' in doc


class TestMinutesSection:
    """实施/回访纪要栏目：指标卡 / 蓝底汇总条 / 类型筛选 / 组块折叠卡片流 / 折叠原文 / 月报无点评 / 转义。"""

    def test_section_rendered_with_stats_summary_and_cards(self):
        doc = render_share_html(_full_context())
        # 指标卡四项 + 蓝底汇总条（零提交成员）
        assert "实施纪要数" in doc and "回访纪要数" in doc and "参与人数" in doc
        assert "当日零纪要人数" in doc
        assert 'class="minutes-summary"' in doc
        assert "李四（实施一组）" in doc
        # 组块：组头（组名 + 组内统计）+ 首组默认展开 + 卡片带类型筛选维度
        assert '<details class="min-group" open>' in doc
        assert "提交 1 人 · 实施 1 条 · 回访 1 条" in doc
        assert '<span class="mg-zero">未提交 1 人</span>' in doc
        assert 'class="min-card" data-type="implementation"' in doc
        assert 'class="min-card" data-type="visit"' in doc
        # 类型标签配色（_tag 前缀拼接：info=实施 / success=回访）
        assert '<span class="tag tag-info">实施纪要</span>' in doc
        assert '<span class="tag tag-success">回访纪要</span>' in doc
        # 卡片：类型标签 + 姓名（组）+ 基本信息要点 + 折叠原文
        assert "孟然（实施一组）" in doc
        assert "客户名：太原嘉多悦" in doc
        assert 'data-target="minutes"' in doc
        sec = doc[doc.index('id="sec-minutes"') :]
        assert '<details class="min-original">' in sec
        assert "一、基本信息" in sec and "三、客户问题及方案" in sec  # 原文重组含节标题

    def test_multi_group_first_open_second_collapsed(self):
        context = _full_context()
        payload = context["modules"]["minutes"]
        second = copy.deepcopy(payload["groups"][0])
        second["group_id"] = 2
        second["group_name"] = "实施二组"
        second["members"][0]["staff_name"] = "王五"
        second["members"][0]["items"] = [second["members"][0]["items"][1]]  # 仅回访条目
        payload["groups"].append(second)
        doc = render_share_html(context)
        # 首组展开、第二组折叠（无 open 标记）
        assert doc.index('<details class="min-group" open>') < doc.index("实施二组")
        assert '<details class="min-group"><summary>' in doc
        # 第二组组头统计按组内数据计算（1 人 1 回访，零纪要李四属一组不计入）
        sec = doc[doc.index("实施二组") :]
        assert "提交 1 人 · 实施 0 条 · 回访 1 条" in sec
        # 类型筛选 chips（全部/实施/回访）+ 搜索框 + 计数
        assert 'data-dim="type"' in doc
        assert 'data-val="implementation"' in doc and 'data-val="visit"' in doc
        assert 'data-count="minutes"' in doc

    def test_filter_controller_extended_for_cards(self):
        doc = render_share_html(_full_context())
        # 通用筛选控制器行选择器覆盖纪要卡片 + 组块联动隐藏/展开恢复逻辑
        assert "table.tbl tbody tr, .min-card" in doc
        assert "details.min-group" in doc
        assert "filterActive" in doc

    def test_comment_blocks_and_dedup_tag(self):
        doc = render_share_html(_full_context())
        sec = doc[doc.index('id="sec-minutes"') :]
        for label in ("问题/方案", "当日工作", "老板视角", "异常", "提示"):
            assert label in sec  # 五段点评分块
        assert "当日重复，已合并" in doc  # dedup 标注

    def test_monthly_renders_without_comment(self):
        context = _full_context()
        context["monthly"] = True
        context["slot_label"] = "月报"
        doc = render_share_html(context)
        sec = doc[doc.index('id="sec-minutes"') :]
        assert "零纪要人数" in sec and "当日零纪要人数" not in sec  # 月报口径标签
        assert "当月纪要提交情况" in sec
        # 条目 comment=None（回访条目）不渲染点评块：实施卡片 5 段 + 回访卡片 0 段
        assert sec.count('class="mc-row"') == 5

    def test_minutes_none_omits_section(self):
        context = _full_context()
        context["modules"]["minutes"] = None
        doc = render_share_html(context)
        assert "实施 / 回访纪要" not in doc
        assert 'data-target="minutes"' not in doc

    def test_only_minutes_renumbers_to_first(self):
        context = {"report_date": "2026-11-04", "slot_label": "白天", "modules": {"minutes": _minutes_payload()}}
        doc = render_share_html(context)
        assert "一、实施 / 回访纪要" in doc  # 编号连续重排
        assert doc.count("<section ") == 1

    def test_minutes_text_escaped_against_xss(self):
        context = _full_context()
        item = context["modules"]["minutes"]["groups"][0]["members"][0]["items"][0]
        item["base_info"] = "<script>alert(1)</script>"
        item["comment"]["boss_view"] = "<img src=x onerror=alert(2)>"
        item["today_work"] = "<b>加粗注入</b>"
        doc = render_share_html(context)
        assert "<script>alert(1)</script>" not in doc
        assert "&lt;script&gt;" in doc
        assert "<img src=x onerror=alert(2)>" not in doc
        assert "&lt;img src=x onerror=alert(2)&gt;" in doc
        assert "<b>加粗注入</b>" not in doc


class TestRequirementSection:
    """需求分析清单栏目：统计卡 / 口径提示 / 筛选 chips / 组分块 / 客户追溯标签。"""

    def test_summary_stats_and_priority_tip(self):
        doc = render_share_html(_full_context())
        assert "组数" in doc and "需求项" in doc and "P1 需求" in doc and "涉及客户" in doc
        assert "影响业务主流程" in doc  # 优先级口径提示条

    def test_grouped_table_with_data_attrs(self):
        doc = render_share_html(_full_context())
        # 限定需求清单栏目内计数（诉求栏目也有 group-row，全文档计数会叠加）
        req_start = doc.index('id="sec-requirement"')
        req_end = doc.index("<section", req_start + 10)
        req_html = doc[req_start:req_end]
        # 组标题行（2 组）+ 明细行 data-* 筛选维度
        assert req_html.count('class="group-row"') == 2
        assert 'data-group="AI组"' in req_html and 'data-group="交付组"' in req_html
        assert (
            'data-priority="P1"' in req_html and 'data-priority="P2"' in req_html and 'data-priority="P3"' in req_html
        )
        assert (
            'data-module="订单"' in req_html and 'data-module="采购"' in req_html and 'data-module="分拣"' in req_html
        )
        # 优先级药丸配色
        assert "prio prio-p1" in req_html and "prio prio-p2" in req_html and "prio prio-p3" in req_html

    def test_filter_chips_rendered(self):
        doc = render_share_html(_full_context())
        assert 'data-dim="group"' in doc
        assert 'data-dim="priority"' in doc
        assert 'data-dim="module"' in doc
        assert doc.count('data-role="search"') >= 7  # 各可筛选栏目均有搜索框

    def test_customer_tags_carry_jump_payload(self):
        doc = render_share_html(_full_context())
        # 客户名可点击：data-cust 供 JS 跳转超时清单筛选，title 带企微群名
        assert 'data-cust="张三"' in doc
        assert 'title="企微群：观麦1群"' in doc


class TestDemandSection:
    """诉求内容分析栏目（恢复）：统计卡 / 主题分布与高频问题 / 组别与分类筛选 / 组分块表。"""

    def test_summary_stats_rendered(self):
        doc = render_share_html(_full_context())
        assert "组数" in doc and "诉求项" in doc and "未绑定诉求" in doc
        assert "主题分布" in doc and "高频问题" in doc
        assert "物流进度" in doc and "退款什么时候到账" in doc

    def test_grouped_table_with_category_attrs(self):
        doc = render_share_html(_full_context())
        # 组标题行 + 明细行 data-* 筛选维度（组别沿用 data-group，分类 data-category）
        assert 'data-group="AI组"' in doc and 'data-group="未绑定"' in doc
        assert 'data-category="consultation"' in doc and 'data-category="complaint"' in doc
        # 分类中文标签 tag
        assert 'tag tag-info">咨询' in doc and 'tag tag-error">投诉' in doc
        # 来源客户（客户名 + 群名副文本）
        assert "张三" in doc and "观麦1群" in doc

    def test_filter_chips_rendered(self):
        doc = render_share_html(_full_context())
        # 诉求栏目：组别/分类 chips（data-dim）+ 搜索框 + 计数
        assert 'data-dim="group"' in doc
        assert 'data-dim="category"' in doc
        assert 'data-count="demand"' in doc

    def test_demand_content_escaped_against_xss(self):
        context = _full_context()
        item = context["modules"]["demand"]["groups"][0]["items"][0]
        item["title"] = "<script>alert(3)</script>"
        item["detail"] = "<img src=x onerror=alert(4)>"
        doc = render_share_html(context)
        assert "<script>alert(3)</script>" not in doc
        assert "&lt;script&gt;" in doc
        assert "<img src=x onerror=alert(4)>" not in doc

    def test_demand_module_none_omits_section(self):
        context = _full_context()
        context["modules"]["demand"] = None
        doc = render_share_html(context)
        assert "诉求内容分析" not in doc


class TestSectionInteractions:
    """筛选 / 分页 / 导出交互骨架（静态标记断言，行为由内嵌 JS 驱动）。"""

    def test_timeout_toolbar_and_pager(self):
        doc = render_share_html(_full_context())
        assert 'data-dim="status"' in doc  # 状态筛选（仅超时/仅未回复）
        assert '<option value="timeout">' in doc and '<option value="unanswered">' in doc
        assert "data-pager" in doc  # 客户端分页容器
        assert 'data-page-size="50"' in doc  # 仅超时清单启用分页
        assert 'data-count="timeout"' in doc

    def test_export_buttons_per_section_and_all(self):
        doc = render_share_html(_full_context())
        assert 'data-export="all"' in doc
        export_keys = (
            "overview",
            "staff",
            "group_reply",
            "timeout",
            "behavior",
            "requirement",
            "service",
            "product",
            "volume",
        )
        for key in export_keys:
            assert f'data-export="{key}"' in doc

    def test_section_csv_exports_rows_across_pages(self):
        """导出=当前筛选命中的全部数据行：CSV 行过滤仅排除筛选隐藏（hidden），不再排除非当前分页的行（pg-hidden）。"""
        doc = render_share_html(_full_context())
        assert "tr.classList.contains('hidden')" in doc
        assert "classList.contains('hidden') || tr.classList.contains('pg-hidden')" not in doc

    def test_monthly_context_renumbers_sections(self):
        # 月报六栏（纯统计 + 超时清单）：编号连续重排一~六，无 LLM 栏目
        full = _full_context()
        context = {
            "report_date": "2026-08-31",
            "slot_label": "月报（整月）",
            "monthly": True,
            "modules": {
                "overview": full["modules"]["overview"],
                "staff": full["modules"]["staff"],
                "group_reply": full["modules"]["group_reply"],
                "timeout": full["modules"]["timeout"],
                "behavior": full["modules"]["behavior"],
                "volume": full["modules"]["volume"],
            },
        }
        doc = render_share_html(context)
        assert "六、客户咨询量 TOP" in doc
        # LLM 栏目不渲染（按编号标题断言，避免命中 CSS 注释中的栏目字样）
        assert "六、需求分析清单" not in doc and "七、服务效果分析" not in doc and "八、产品 / 活动问题" not in doc
        assert doc.count('class="nav-item') == 6


def _group_reply_only_context(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """构造仅含群回复统计模块的分享上下文（部门分表断言用）。"""
    return {
        "report_date": "2026-08-24",
        "slot_label": "白天 (09:00-18:30)",
        "modules": {"group_reply": items},
    }


class TestGroupReplySectionDepartmentGrouping:
    """模块三按部门分表渲染（与页面模块三规则一致）。"""

    def test_tables_ordered_by_department_id_then_unassigned(self):
        # 部门id升序（101 售后技术支持组 → 201 交付服务组），无部门项归末尾「未分配部门」表
        doc = render_share_html(
            _group_reply_only_context(
                [
                    {
                        "responder_wx_user_id": "wx_001",
                        "staff_name": "王五",
                        "department_id": 201,
                        "department_name": "交付服务组",
                        "replied_room_count": 9,
                        "message_count": 50,
                    },
                    {
                        "responder_wx_user_id": "wx_003",
                        "staff_name": "孙八",
                        "department_id": 201,
                        "department_name": "交付服务组",
                        "replied_room_count": 3,
                        "message_count": 12,
                    },
                    {
                        "responder_wx_user_id": "wx_002",
                        "staff_name": "赵六",
                        "department_id": 101,
                        "department_name": "售后技术支持组",
                        "replied_room_count": 5,
                        "message_count": 20,
                    },
                    {
                        "responder_wx_user_id": "wx_777",
                        "staff_name": "-",
                        "replied_room_count": 2,
                        "message_count": 6,
                    },
                ]
            )
        )
        assert doc.count('<div class="dept-title">') == 3
        # 表序按部门id升序 → 未分配部门（工具条下拉中也含部门名，按 dept-title 块断言表序）
        assert (
            doc.index('<div class="dept-title">售后技术支持组')
            < doc.index('<div class="dept-title">交付服务组')
            < doc.index('<div class="dept-title">未分配部门')
        )
        # 组内保持回复量(群)降序的行序
        assert doc.index("赵六") < doc.index("王五") < doc.index("孙八") < doc.index("wx_777")
        # 部门名缺失回退「未命名部门」
        doc2 = render_share_html(
            _group_reply_only_context(
                [
                    {
                        "responder_wx_user_id": "wx_001",
                        "staff_name": "王五",
                        "department_id": 301,
                        "department_name": "",
                        "replied_room_count": 1,
                        "message_count": 2,
                    }
                ]
            )
        )
        assert "未命名部门" in doc2

    def test_legacy_items_without_department_fallback_single_table(self):
        # 历史数据（全部无 department_id）回退单张总表：无分组标题、无「未分配部门」
        doc = render_share_html(
            _group_reply_only_context(
                [
                    {
                        "responder_wx_user_id": "wx_001",
                        "staff_name": "王五",
                        "replied_room_count": 9,
                        "message_count": 50,
                    },
                    {
                        "responder_wx_user_id": "wx_777",
                        "staff_name": "-",
                        "replied_room_count": 2,
                        "message_count": 6,
                    },
                ]
            )
        )
        assert '<div class="dept-title">' not in doc
        assert "未分配部门" not in doc
        assert "王五" in doc and "wx_777" in doc


class TestTimeoutScopeNote:
    """超时清单区块口径说明：月报带 scope_note 渲染说明行，日报不带不受影响。"""

    def test_scope_note_rendered_as_hint(self):
        context = _full_context()
        context["slot_label"] = "月报（整月）"
        context["modules"]["timeout"]["scope_note"] = "仅统计白天(09:00-18:30)时段"
        doc = render_share_html(context)
        assert "仅统计白天(09:00-18:30)时段" in doc
        assert 'class="hint"' in doc

    def test_daily_context_without_scope_note_unchanged(self):
        doc = render_share_html(_full_context())
        assert "仅统计白天" not in doc


class TestMonthlyReplyRoomScope:
    """回复量口径：月报（monthly=True）表头「回复量(群·日)」+ 口径注记，日报保持「回复量(群)」。"""

    def test_monthly_headers_and_scope_note(self):
        context = _full_context()
        context["slot_label"] = "月报（整月）"
        context["monthly"] = True
        doc = render_share_html(context)
        # 员工时效（独占/共享/未匹配）与群回复统计各表均为群·日表头
        assert doc.count("回复量(群·日)") >= 4
        assert "回复量(群)" not in doc.replace("回复量(群·日)", "")
        # 口径注记渲染为 hint 行：员工时效（事件口径）与群回复统计（消息口径）文案并存
        assert "员工在群发送过消息即计入" in doc
        assert "每个自然日每个群记 1 次，整月累加" in doc
        assert 'class="hint"' in doc

    def test_daily_headers_unchanged_without_note(self):
        doc = render_share_html(_full_context())
        assert "回复量(群)" in doc
        assert "回复量(群·日)" not in doc
        assert "每个自然日每个群记 1 次" not in doc
        assert "发送过消息即计入" not in doc

    def test_monthly_flag_defaults_false_for_legacy_context(self):
        """历史 context 无 monthly 键时按日报渲染（向后兼容）。"""
        context = _full_context()
        context["slot_label"] = "月报（整月）"
        doc = render_share_html(context)
        assert "回复量(群)" in doc
        assert "回复量(群·日)" not in doc
