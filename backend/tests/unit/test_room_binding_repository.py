#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_room_binding_repository.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 单测 — 统一群绑定仓储（单人/多人/部门/混绑解析、部门成员实时展开、替换语义、覆盖率集合）

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.room_binding import RoomBinding
from app.models.staff import Staff
from app.repositories.room_binding import RoomBindingRepository


async def _add_staff(db: AsyncSession, wx: str, name: str, department_id: Any = None) -> Staff:
    """插入一名在职员工。"""
    staff = Staff(wx_user_id=wx, name=name, department_id=department_id)
    db.add(staff)
    await db.flush()
    return staff


async def _add_department(db: AsyncSession, name: str) -> Department:
    """插入一个部门。"""
    dept = Department(name=name)
    db.add(dept)
    await db.flush()
    return dept


async def test_single_staff_binding_exclusive(db_session: AsyncSession) -> None:
    """单人绑定 → 独占模式，集合为该员工 wx_user_id。"""
    staff = await _add_staff(db_session, "wx_a", "张三")
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [staff.id])
    await db_session.flush()

    result = await repo.resolve_responders(["r1"])

    assert result["r1"].responder_wx_user_ids == {"wx_a"}
    assert result["r1"].mode == "exclusive"
    assert result["r1"].responder_staff_ids == {staff.id}


async def test_multi_staff_binding_shared_union(db_session: AsyncSession) -> None:
    """多人绑定 → 并集共享模式。"""
    s1 = await _add_staff(db_session, "wx_a", "张三")
    s2 = await _add_staff(db_session, "wx_b", "李四")
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [s1.id, s2.id])
    await db_session.flush()

    result = await repo.resolve_responders(["r1"])

    assert result["r1"].responder_wx_user_ids == {"wx_a", "wx_b"}
    assert result["r1"].mode == "shared"


async def test_department_binding_expands_active_members(db_session: AsyncSession) -> None:
    """部门绑定 → 实时展开为在职成员并集，模式 shared；离职员工不参与展开。"""
    dept = await _add_department(db_session, "客服部")
    s1 = await _add_staff(db_session, "wx_x", "小王", dept.id)
    await _add_staff(db_session, "wx_y", "小李", dept.id)
    off = await _add_staff(db_session, "wx_off", "离职员工", dept.id)
    off.is_active = False
    await db_session.flush()

    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [], [dept.id])
    await db_session.flush()

    result = await repo.resolve_responders(["r1"])

    assert result["r1"].responder_wx_user_ids == {"wx_x", "wx_y"}
    assert result["r1"].mode == "shared"
    assert s1.id in result["r1"].responder_staff_ids


async def test_mixed_binding_union(db_session: AsyncSession) -> None:
    """员工 + 部门混绑 → 员工与部门成员并集。"""
    dept = await _add_department(db_session, "售后部")
    await _add_staff(db_session, "wx_x", "部员A", dept.id)
    s2 = await _add_staff(db_session, "wx_b", "直绑员工")

    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [s2.id], [dept.id])
    await db_session.flush()

    result = await repo.resolve_responders(["r1"])

    assert result["r1"].responder_wx_user_ids == {"wx_x", "wx_b"}
    assert result["r1"].mode == "shared"


async def test_department_membership_change_reflects_immediately(db_session: AsyncSession) -> None:
    """部门成员变动（新入职）即时生效，无需改绑定行。"""
    dept = await _add_department(db_session, "客服部")
    await _add_staff(db_session, "wx_x", "小王", dept.id)
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [], [dept.id])
    await db_session.flush()

    result1 = await repo.resolve_responders(["r1"])
    await _add_staff(db_session, "wx_new", "新同事", dept.id)
    result2 = await repo.resolve_responders(["r1"])

    assert result1["r1"].responder_wx_user_ids == {"wx_x"}
    assert result2["r1"].responder_wx_user_ids == {"wx_x", "wx_new"}


async def test_inactive_staff_binding_skipped(db_session: AsyncSession) -> None:
    """仅绑定离职员工 → 集合为空，该群不出现在结果中。"""
    staff = await _add_staff(db_session, "wx_gone", "离职")
    staff.is_active = False
    await db_session.flush()
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [staff.id])
    await db_session.flush()

    result = await repo.resolve_responders(["r1"])

    assert "r1" not in result


async def test_replace_revives_and_soft_deletes(db_session: AsyncSession) -> None:
    """全量替换：新增缺失、复活同键已删行、软删除多余行（唯一键不冲突）。"""
    s1 = await _add_staff(db_session, "wx_a", "张三")
    s2 = await _add_staff(db_session, "wx_b", "李四")
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [s1.id])
    await db_session.flush()

    await repo.replace_room_bindings("r1", [s2.id])  # 替换为 s2：s1 行软删、s2 行新增
    await db_session.flush()

    rows = await repo.list_room_bindings("r1")
    assert [(r.target_type, r.target_id) for r in rows] == [("staff", s2.id)]
    result = await repo.resolve_responders(["r1"])
    assert result["r1"].responder_wx_user_ids == {"wx_b"}

    await repo.replace_room_bindings("r1", [s1.id])  # 换回 s1：应复活既有 s1 行而非重复插入
    await db_session.flush()

    from sqlalchemy import select

    total = list((await db_session.execute(select(RoomBinding).where(RoomBinding.roomid == "r1"))).scalars().all())
    assert len(total) == 2  # s1（复活） + s2（软删），无重复行
    active = await repo.list_room_bindings("r1")
    assert [(r.target_type, r.target_id) for r in active] == [("staff", s1.id)]


async def test_list_active_roomids(db_session: AsyncSession) -> None:
    """有绑定群集合（覆盖率治理）：软删行不计入。"""
    s1 = await _add_staff(db_session, "wx_a", "张三")
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [s1.id])
    await repo.replace_room_bindings("r2", [s1.id])
    await repo.replace_room_bindings("r2", [])  # r2 清空
    await db_session.flush()

    assert await repo.list_active_roomids() == {"r1"}


async def test_bulk_replace_owner_bindings(db_session: AsyncSession) -> None:
    """批量单人绑定/清除（导入路径）：binds 替换为单人、clears 清空。"""
    s1 = await _add_staff(db_session, "wx_a", "张三")
    s2 = await _add_staff(db_session, "wx_b", "李四")
    repo = RoomBindingRepository(db_session)
    await repo.bulk_replace_owner_bindings(binds=[("r1", s1.id), ("r2", s2.id)], clears=[])
    await db_session.flush()
    await repo.bulk_replace_owner_bindings(binds=[("r1", s2.id)], clears=["r2"])
    await db_session.flush()

    result = await repo.resolve_responders(["r1", "r2"])
    assert result["r1"].responder_wx_user_ids == {"wx_b"}
    assert "r2" not in result
