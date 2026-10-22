#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_migrate_room_bindings.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 单测 — 绑定组 → 统一绑定迁移脚本（幂等重放 / 隐式组与显式组转化 / owner 快照回填）

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_group import BindingGroup, BindingGroupMember, BindingGroupRoom
from app.models.room import Room
from app.models.staff import Staff
from app.repositories.room_binding import RoomBindingRepository
from scripts.migrate_binding_groups_to_room_bindings import migrate_bindings


async def _add_group(
    db: AsyncSession,
    name: str,
    staff_ids: list,
    roomids: list,
    mode: str = "auto",
    time_slot: str = "all",
) -> None:
    """插入一个活跃绑定组（含成员与群）。"""
    group = BindingGroup(name=name, time_slot=time_slot, mode=mode, is_active=True)
    db.add(group)
    await db.flush()
    for sid in staff_ids:
        db.add(BindingGroupMember(binding_group_id=group.id, staff_id=sid))
    for rid in roomids:
        db.add(BindingGroupRoom(binding_group_id=group.id, roomid=rid))
    await db.flush()


async def test_migrate_converts_and_is_idempotent(db_session: AsyncSession) -> None:
    """
    隐式 owner 组与显式组的「成员 × 群」全部转为 (roomid, staff) 绑定行；
    重放第二次新增/复活均为 0；owner 快照按单人回填、多人清空。
    """
    s1 = Staff(wx_user_id="wx_a", name="张三")
    s2 = Staff(wx_user_id="wx_b", name="李四")
    s3 = Staff(wx_user_id="wx_c", name="王五")
    db_session.add_all([s1, s2, s3])
    await db_session.flush()
    db_session.add_all(
        [
            Room(roomid="r_owner", room_name="单人绑定群"),
            Room(
                roomid="r_shared", room_name="共享群", owner_staff_id=s1.id, owner_wx_user_id="wx_a", owner_name="张三"
            ),
        ]
    )
    await db_session.flush()
    await _add_group(db_session, "owner:r_owner", [s1.id], ["r_owner"], mode="exclusive")
    await _add_group(db_session, "新架构", [s2.id, s3.id], ["r_shared"])

    first = await migrate_bindings(db_session)
    await db_session.flush()

    assert first["implicit_groups"] == 1
    assert first["explicit_groups"] == 1
    assert first["target_bindings"] == 3  # r_owner×s1 + r_shared×(s2, s3)
    assert first["inserted"] == 3

    repo = RoomBindingRepository(db_session)
    result = await repo.resolve_responders(["r_owner", "r_shared"])
    assert result["r_owner"].responder_wx_user_ids == {"wx_a"}
    assert result["r_owner"].mode == "exclusive"
    assert result["r_shared"].responder_wx_user_ids == {"wx_b", "wx_c"}
    assert result["r_shared"].mode == "shared"

    # owner 快照：单人回填，多人清空
    from sqlalchemy import select

    rooms = {r.roomid: r for r in (await db_session.execute(select(Room))).scalars().all()}
    assert rooms["r_owner"].owner_wx_user_id == "wx_a"
    assert rooms["r_shared"].owner_staff_id is None
    assert first["owner_snapshots_set"] == 1
    assert first["owner_snapshots_cleared"] == 1

    # 幂等重放：新增/复活为 0
    second = await migrate_bindings(db_session)
    await db_session.flush()
    assert second["inserted"] == 0
    assert second["revived"] == 0
    assert second["unchanged"] == 3


async def test_migrate_revives_soft_deleted_binding(db_session: AsyncSession) -> None:
    """迁移目标已存在但被软删的绑定行 → 复活而非重复插入。"""
    s1 = Staff(wx_user_id="wx_a", name="张三")
    db_session.add(s1)
    await db_session.flush()
    await _add_group(db_session, "owner:r1", [s1.id], ["r1"], mode="exclusive")
    repo = RoomBindingRepository(db_session)
    await repo.replace_room_bindings("r1", [s1.id])
    await repo.replace_room_bindings("r1", [])  # 软删该绑定行
    await db_session.flush()

    summary = await migrate_bindings(db_session)
    await db_session.flush()

    assert summary["revived"] == 1
    assert summary["inserted"] == 0
    result = await repo.resolve_responders(["r1"])
    assert result["r1"].responder_wx_user_ids == {"wx_a"}
