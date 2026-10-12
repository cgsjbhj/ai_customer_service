#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_demand.py
# @Author: 万思磊
# @Date: 2026/9/26
# @Desc: 诉求内容分析查询服务 — roomid → 群负责人所属部门映射 + 按组别分组（查询端点/导出/分享共用口径）

from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.department import DepartmentRepository
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.schemas.chat_analysis_report import (
    DemandGroupOut,
    DemandItemOut,
    DemandListResponse,
    DemandQuestionOut,
    DemandSummary,
    DemandTopicOut,
    demand_category_label,
)

# 未绑定组名：群未绑定负责人 / 负责人非活跃 / 负责人无部门 / 来源群不可追溯时归入该组（置底展示）
DEMAND_UNBOUND_GROUP = "未绑定"


async def map_roomid_to_owner_departments(db: AsyncSession, roomids: List[str]) -> Dict[str, str]:
    """
    批量查询 roomid → 群负责人所属部门名（现势数据；仅活跃群 + 活跃负责人）。

    :param db: 异步数据库会话
    :type db: AsyncSession
    :param roomids: 企微群聊 ID 列表
    :type roomids: List[str]
    :return: roomid → 部门名映射；未绑定/无部门的群不在结果中（调用方按未绑定兜底）
    :rtype: Dict[str, str]
    """
    if not roomids:
        return {}
    room_owner = await RoomRepository(db).map_roomid_to_owner_userid(roomids)
    if not room_owner:
        return {}
    staff_map = await StaffRepository(db).map_active_by_wx_user_ids(list(set(room_owner.values())))
    if not staff_map:
        return {}
    dept_ids = sorted({s.department_id for s in staff_map.values() if s.department_id})
    dept_names = await DepartmentRepository(db).map_names_by_ids(dept_ids) if dept_ids else {}
    wx_to_dept = {wx: dept_names.get(s.department_id) for wx, s in staff_map.items()}
    return {roomid: dept for roomid, wx in room_owner.items() if (dept := wx_to_dept.get(wx)) is not None}


def group_demands_by_owner_department(
    demand_payload: Dict[str, Any],
    room_dept: Dict[str, str],
    dept_order: Optional[List[str]] = None,
) -> DemandListResponse:
    """
    把诉求内容分析原始载荷按「群负责人所属部门」分组组装为响应结构（纯函数，不查库）。

    组别口径：demand 项的 roomid 经 room_dept 映射到部门名；映射缺失归「未绑定」组置底。
    部门组顺序按 dept_order（部门表序），未出现在 dept_order 中的部门名按字典序补在后面。

    :param demand_payload: 落库的 demand_analysis_json 原始结构（topics/demands/top_questions）
    :type demand_payload: Dict[str, Any]
    :param room_dept: roomid → 部门名映射（map_roomid_to_owner_departments 产出）
    :type room_dept: Dict[str, str]
    :param dept_order: 部门名顺序（部门表活跃顺序），None 时不排序按出现序
    :type dept_order: Optional[List[str]]
    :return: 组别分组 + 辅助摘要 + 统计摘要的响应结构
    :rtype: DemandListResponse
    """
    grouped_items: Dict[str, List[DemandItemOut]] = {}
    category_counts: Dict[str, int] = {}
    for raw in demand_payload.get("demands") or []:
        if not isinstance(raw, dict):
            continue
        category = str(raw.get("category") or "")
        item = DemandItemOut(
            category=category,
            category_label=demand_category_label(category),
            title=str(raw.get("title") or ""),
            detail=str(raw.get("detail") or ""),
            customer_name=raw.get("customer_name"),
            roomid=raw.get("roomid"),
            room_name=raw.get("room_name"),
            owner_group=room_dept.get(str(raw.get("roomid") or ""), DEMAND_UNBOUND_GROUP),
            evidence_message_ids=[str(mid) for mid in raw.get("evidence_message_ids") or []],
        )
        grouped_items.setdefault(item.owner_group, []).append(item)
        label_key = item.category_label or "未分类"
        category_counts[label_key] = category_counts.get(label_key, 0) + 1

    group_names = list(grouped_items.keys())
    if dept_order:
        order_index = {name: idx for idx, name in enumerate(dept_order)}
        known = sorted((name for name in group_names if name in order_index), key=lambda n: order_index[n])
        unknown = sorted(name for name in group_names if name not in order_index and name != DEMAND_UNBOUND_GROUP)
    else:
        known = [name for name in group_names if name != DEMAND_UNBOUND_GROUP]
        unknown = []
    unbound = [DEMAND_UNBOUND_GROUP] if DEMAND_UNBOUND_GROUP in grouped_items else []
    ordered_names = known + unknown + unbound

    groups = [DemandGroupOut(group_name=name, items=grouped_items[name]) for name in ordered_names]
    summary = DemandSummary(
        group_count=len(groups),
        item_count=sum(len(g.items) for g in groups),
        category_counts=category_counts,
        unbound_count=len(grouped_items.get(DEMAND_UNBOUND_GROUP, [])),
    )
    topics = [
        DemandTopicOut(
            topic=str(t.get("topic") or ""),
            count=int(t.get("count") or 0),
            sample_question=t.get("sample_question"),
        )
        for t in demand_payload.get("topics") or []
        if isinstance(t, dict)
    ]
    top_questions = [
        DemandQuestionOut(question=str(q.get("question") or "").strip(), count=int(q.get("count") or 0))
        for q in demand_payload.get("top_questions") or []
        if isinstance(q, dict) and str(q.get("question") or "").strip()
    ]
    top_questions.sort(key=lambda q: q.count, reverse=True)
    return DemandListResponse(groups=groups, topics=topics, top_questions=top_questions[:8], summary=summary)
