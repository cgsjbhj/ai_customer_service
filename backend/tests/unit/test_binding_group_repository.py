#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_group_repository.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 绑定组仓储 resolve_responders / ensure_owner_binding 真实 DB 单测

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_group import BindingGroup, BindingGroupMember, BindingGroupRoom
from app.models.staff import Staff
from app.repositories.binding_group import BindingGroupRepository


async def _add_group(db: AsyncSession, name: str, time_slot: str, staff_ids, roomids) -> BindingGroup:
    """辅助：建组 + 成员 + 群。"""
    group = BindingGroup(name=name, time_slot=time_slot, mode="auto", is_active=True)
    db.add(group)
    await db.flush()
    for sid in staff_ids:
        db.add(BindingGroupMember(binding_group_id=group.id, staff_id=sid))
    for rid in roomids:
        db.add(BindingGroupRoom(binding_group_id=group.id, roomid=rid))
    await db.flush()
    return group


async def test_resolve_responders_mode_and_time_slot(db_session: AsyncSession) -> None:
    """独占(1人)/共享(≥2人)派生；time_slot=all 命中所有时段；evening 组对 day 不命中。"""
    s1 = Staff(wx_user_id="wx_a", name="A")
    s2 = Staff(wx_user_id="wx_b", name="B")
    db_session.add_all([s1, s2])
    await db_session.flush()

    await _add_group(db_session, "g-exclusive", "day", [s1.id], ["r1"])
    await _add_group(db_session, "g-shared", "all", [s1.id, s2.id], ["r2"])
    await _add_group(db_session, "g-evening", "evening", [s1.id], ["r3"])

    result = await BindingGroupRepository(db_session).resolve_responders(["r1", "r2", "r3", "r_none"], "day")

    assert result["r1"].mode == "exclusive"
    assert result["r1"].responder_wx_user_ids == {"wx_a"}
    assert result["r1"].responder_staff_ids == {s1.id}

    assert result["r2"].mode == "shared"
    assert result["r2"].responder_wx_user_ids == {"wx_a", "wx_b"}
    assert result["r2"].responder_staff_ids == {s1.id, s2.id}

    # evening 组对 day 报告不命中；无绑定群不出现
    assert "r3" not in result
    assert "r_none" not in result


async def test_resolve_responders_evening_slot_hits_all_group(
    db_session: AsyncSession,
) -> None:
    """evening 报告命中 time_slot ∈ {evening, all}，不命中 day 组。"""
    s1 = Staff(wx_user_id="wx_e", name="E")
    db_session.add(s1)
    await db_session.flush()
    await _add_group(db_session, "g-day", "day", [s1.id], ["rd"])
    await _add_group(db_session, "g-all", "all", [s1.id], ["ra"])

    result = await BindingGroupRepository(db_session).resolve_responders(["rd", "ra"], "evening")
    assert "rd" not in result  # day 组不命中 evening
    assert result["ra"].mode == "exclusive"
    assert result["ra"].responder_wx_user_ids == {"wx_e"}


async def test_ensure_owner_binding_creates_implicit_group(
    db_session: AsyncSession,
) -> None:
    """设置 owner → 生成隐式 exclusive/all 绑定组，配对口径可解析。"""
    s = Staff(wx_user_id="wx_owner", name="Owner")
    db_session.add(s)
    await db_session.flush()

    repo = BindingGroupRepository(db_session)
    await repo.ensure_owner_binding("room-x", s.id)
    await db_session.flush()

    res = await repo.resolve_responders(["room-x"], "day")
    assert "room-x" in res
    assert res["room-x"].mode == "exclusive"
    assert res["room-x"].responder_wx_user_ids == {"wx_owner"}
    assert res["room-x"].responder_staff_ids == {s.id}


async def test_ensure_owner_binding_clear(db_session: AsyncSession) -> None:
    """清除 owner(staff_id=None) → 隐式组失效，口径不再命中。"""
    s = Staff(wx_user_id="wx_clr", name="Clr")
    db_session.add(s)
    await db_session.flush()
    repo = BindingGroupRepository(db_session)
    await repo.ensure_owner_binding("room-y", s.id)
    await db_session.flush()
    await repo.ensure_owner_binding("room-y", None)  # 清除
    await db_session.flush()

    res = await repo.resolve_responders(["room-y"], "day")
    assert "room-y" not in res
