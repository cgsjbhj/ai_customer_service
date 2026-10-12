#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_demand.py
# @Author: 万思磊
# @Date: 2026/9/26
# @Desc: 诉求内容分析分组服务测试 — 负责人部门映射 + 按组别分组（未绑定置底/部门表序/历史数据格式）

from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import AsyncMock

from app.agents.chat_analysis_report.schemas import DemandAnalysisResult, DemandQuestion
from app.services.chat_analysis_demand import (
    DEMAND_UNBOUND_GROUP,
    group_demands_by_owner_department,
    map_roomid_to_owner_departments,
)


def _payload() -> Dict[str, Any]:
    """构造历史/新格式一致的 demand 原始载荷（两部门 + 未绑定 + 无来源）。"""
    return {
        "topics": [
            {"topic": "物流进度", "count": 3, "sample_question": "什么时候发货", "evidence_message_ids": ["m1"]},
        ],
        "demands": [
            {
                "category": "consultation",
                "title": "咨询物流进度",
                "detail": "客户催发货",
                "customer_name": "客户A",
                "roomid": "room-1",
                "room_name": "群一",
                "evidence_message_ids": ["m1"],
            },
            {
                "category": "complaint",
                "title": "投诉发货慢",
                "detail": "多次催未发",
                "customer_name": "客户B",
                "roomid": "room-2",
                "room_name": "群二",
                "evidence_message_ids": ["m2"],
            },
            {
                "category": "consultation",
                "title": "无绑定群的咨询",
                "detail": "来源不可追溯",
                "customer_name": None,
                "roomid": None,
                "room_name": None,
                "evidence_message_ids": ["m3"],
            },
            {
                "category": "feedback",
                "title": "负责人未绑定的反馈",
                "detail": "群存在但无负责人",
                "customer_name": "客户C",
                "roomid": "room-3",
                "room_name": "群三",
                "evidence_message_ids": ["m4"],
            },
        ],
        "top_questions": [{"question": "什么时候到账", "count": 2, "evidence_message_ids": ["m5"]}],
    }


class TestGroupDemandsByOwnerDepartment:
    """group_demands_by_owner_department 纯函数：分组、排序、摘要。"""

    def test_groups_by_owner_department_with_unbound_last(self) -> None:
        """部门组按表序分块，未绑定组置底；分类中文标签与摘要正确。"""
        room_dept = {"room-1": "AI组", "room-2": "交付组"}
        result = group_demands_by_owner_department(_payload(), room_dept, ["交付组", "AI组"])

        assert [g.group_name for g in result.groups] == ["交付组", "AI组", DEMAND_UNBOUND_GROUP]
        ai_group = result.groups[1]
        assert [i.title for i in ai_group.items] == ["咨询物流进度"]
        assert ai_group.items[0].category_label == "咨询"
        assert ai_group.items[0].owner_group == "AI组"
        # room-3 未在映射中（负责人未绑定）与 roomid 缺失同归未绑定
        unbound = result.groups[2]
        assert [i.title for i in unbound.items] == ["无绑定群的咨询", "负责人未绑定的反馈"]
        assert result.summary.group_count == 3
        assert result.summary.item_count == 4
        assert result.summary.unbound_count == 2
        assert result.summary.category_counts == {"咨询": 2, "投诉": 1, "反馈": 1}
        # 辅助摘要透传
        assert result.topics[0].topic == "物流进度"
        assert result.top_questions[0].question == "什么时候到账"

    def test_unknown_department_sorted_after_known_before_unbound(self) -> None:
        """映射出不在部门表序中的组名排已知组之后、未绑定之前（字典序）。"""
        payload = {
            "demands": [
                {"category": "order", "title": "a", "roomid": "room-x"},
                {"category": "order", "title": "b", "roomid": "room-1"},
                {"category": "order", "title": "c", "roomid": "room-none"},
            ]
        }
        result = group_demands_by_owner_department(payload, {"room-1": "AI组", "room-x": "新组"}, ["AI组"])
        assert [g.group_name for g in result.groups] == ["AI组", "新组", DEMAND_UNBOUND_GROUP]

    def test_empty_payload_returns_empty_response(self) -> None:
        """空载荷（LLM 关闭/失败落库的空结构）返回空分组与零摘要。"""
        result = group_demands_by_owner_department({"topics": [], "demands": [], "top_questions": []}, {})
        assert result.groups == []
        assert result.summary.item_count == 0
        assert result.summary.category_counts == {}

    def test_dirty_rows_skipped_without_error(self) -> None:
        """载荷混入非 dict 脏行时跳过，不抛错（历史数据兜底）。"""
        payload = {"demands": ["bad-row", {"category": "order", "title": "ok", "roomid": "room-1"}]}
        result = group_demands_by_owner_department(payload, {"room-1": "AI组"})
        assert [i.title for i in result.groups[0].items] == ["ok"]

    def test_top_questions_legacy_shell_rows_filtered_and_capped(self) -> None:
        """历史空壳条目（缺 question 字段）过滤；有效条目按 count 降序取 TOP 8。"""
        shell_rows = [{"evidence_message_ids": [f"e{i}"]} for i in range(20)]  # 2026-10 前落库的坏数据
        valid_rows = [{"question": f"问题{i}", "count": i, "evidence_message_ids": [f"v{i}"]} for i in range(1, 11)]
        payload = {"demands": [], "topics": [], "top_questions": shell_rows + valid_rows}
        result = group_demands_by_owner_department(payload, {})
        assert [q.question for q in result.top_questions] == [f"问题{i}" for i in range(10, 2, -1)]
        assert result.top_questions[0].count == 10


class TestDemandQuestionSchema:
    """DemandQuestion 契约：LLM 输出的 question/count 必须被解析保留（回归：曾用 _EvidenceBase 静默丢字段）。"""

    def test_llm_fields_preserved_after_validate(self) -> None:
        """LLM 按提示词输出的完整条目解析后 question/count 不丢。"""
        parsed = DemandQuestion.model_validate({"question": "什么时候到账", "count": 5, "evidence_message_ids": ["m1"]})
        assert parsed.question == "什么时候到账"
        assert parsed.count == 5
        assert parsed.evidence_message_ids == ["m1"]

    def test_batch_result_keeps_top_question_fields(self) -> None:
        """DemandAnalysisResult 解析 top_questions 时保留 question/count（json_mode 解析路径）。"""
        raw = {
            "topics": [],
            "demands": [],
            "top_questions": [{"question": "q", "count": 2, "evidence_message_ids": []}],
        }
        result = DemandAnalysisResult.model_validate(raw)
        assert result.top_questions[0].question == "q"
        assert result.top_questions[0].count == 2


class TestMapRoomidToOwnerDepartments:
    """map_roomid_to_owner_departments：Room→Staff→Department 三段映射。"""

    async def test_maps_through_room_owner_staff_department(self) -> None:
        """roomid → 负责人 → 部门 全链路映射；无负责人/非活跃/无部门的群不在结果。"""
        from app.services import chat_analysis_demand as demand_mod

        class _FakeRoomRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def map_roomid_to_owner_userid(self, roomids: List[str]) -> Dict[str, str]:
                # room-3 未绑定负责人；room-4 负责人非活跃（不在 staff 映射）
                return {"room-1": "wx-1", "room-2": "wx-2", "room-4": "wx-9"}

        class _FakeStaffRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def map_active_by_wx_user_ids(self, wx_user_ids: List[str]) -> Dict[str, Any]:
                staffs = {
                    "wx-1": SimpleNamespace(department_id=10),
                    "wx-2": SimpleNamespace(department_id=None),  # 无部门
                }
                return {wx: staffs[wx] for wx in wx_user_ids if wx in staffs}

        class _FakeDeptRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def map_names_by_ids(self, department_ids: List[int]) -> Dict[int, str]:
                return {10: "AI组"}

        original = (
            demand_mod.RoomRepository,
            demand_mod.StaffRepository,
            demand_mod.DepartmentRepository,
        )
        demand_mod.RoomRepository = _FakeRoomRepo  # type: ignore[assignment]
        demand_mod.StaffRepository = _FakeStaffRepo  # type: ignore[assignment]
        demand_mod.DepartmentRepository = _FakeDeptRepo  # type: ignore[assignment]
        try:
            result = await map_roomid_to_owner_departments(AsyncMock(), ["room-1", "room-2", "room-3", "room-4"])
        finally:
            demand_mod.RoomRepository, demand_mod.StaffRepository, demand_mod.DepartmentRepository = original
        assert result == {"room-1": "AI组"}

    async def test_empty_roomids_returns_empty(self) -> None:
        """空入参不触发任何查询。"""
        assert await map_roomid_to_owner_departments(AsyncMock(), []) == {}
