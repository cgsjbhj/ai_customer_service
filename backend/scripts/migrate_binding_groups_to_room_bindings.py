#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: migrate_binding_groups_to_room_bindings.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 一次性数据迁移（幂等可重放）— 绑定组模型 → 统一群绑定 room_bindings
#        1) 隐式 owner 组（owner:{roomid}）与显式组的「成员 × 群」全部转为 (roomid, staff) 绑定行
#        2) 唯一键 (roomid, target_type, target_id) 冲突跳过；已逻辑删除的同键行复活
#        3) 回填 Room.owner 派生快照（绑定恰好为单人时回填，多人/部门置空）
#        4) 输出对账汇总；不删除旧表、不改动旧数据（只读保留）
# 用法: cd backend && .venv/Scripts/python.exe scripts/migrate_binding_groups_to_room_bindings.py

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # noqa: E402  允许 scripts 直接运行

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.binding_group import BindingGroup, BindingGroupMember, BindingGroupRoom  # noqa: E402
from app.models.room import Room  # noqa: E402
from app.models.room_binding import RoomBinding  # noqa: E402
from app.models.staff import Staff  # noqa: E402
from utils.logger_setup import logger  # noqa: E402


async def migrate_bindings(db: Any) -> Dict[str, int]:
    """
    执行绑定组 → 统一绑定迁移（幂等）。

    :param db: 异步数据库会话（调用方负责 commit）
    :type db: AsyncSession
    :return: 对账汇总 {implicit_groups, explicit_groups, target_bindings, inserted, revived,
             unchanged, owner_snapshots_set, owner_snapshots_cleared}
    :rtype: Dict[str, int]
    """
    groups = (
        (await db.execute(select(BindingGroup).where(BindingGroup.is_active.is_(True), BindingGroup.is_deleted == 0)))
        .scalars()
        .all()
    )
    group_ids = [g.id for g in groups]
    implicit_count = sum(1 for g in groups if (g.name or "").startswith("owner:"))
    explicit_count = len(groups) - implicit_count

    member_rows: List[Tuple[int, int]] = []
    room_rows: List[Tuple[int, str]] = []
    if group_ids:
        member_rows = (
            await db.execute(
                select(BindingGroupMember.binding_group_id, BindingGroupMember.staff_id)
                .join(Staff, Staff.id == BindingGroupMember.staff_id)
                .where(
                    BindingGroupMember.binding_group_id.in_(group_ids),
                    BindingGroupMember.is_deleted == 0,
                    Staff.is_active.is_(True),
                    Staff.is_deleted == 0,
                )
            )
        ).all()
        room_rows = (
            await db.execute(
                select(BindingGroupRoom.binding_group_id, BindingGroupRoom.roomid).where(
                    BindingGroupRoom.binding_group_id.in_(group_ids),
                    BindingGroupRoom.is_deleted == 0,
                )
            )
        ).all()

    # 1) 目标绑定集合：组内全部群 × 全部成员（隐式 owner 组与显式组同规则）
    members_by_group: Dict[int, Set[int]] = {}
    for gid, sid in member_rows:
        members_by_group.setdefault(gid, set()).add(sid)
    targets: Set[Tuple[str, int]] = set()
    for gid, roomid in room_rows:
        for sid in members_by_group.get(gid, set()):
            targets.add((roomid, sid))

    # 2) 对账既有绑定行：未删的同键跳过，已删的同键复活，缺的插入
    existing_rows = (await db.execute(select(RoomBinding))).scalars().all()
    active_keys = {(r.roomid, r.target_id) for r in existing_rows if r.is_deleted == 0}
    deleted_by_key = {(r.roomid, r.target_id): r for r in existing_rows if r.is_deleted == 1}
    inserted = revived = 0
    for roomid, sid in sorted(targets):
        if (roomid, sid) in active_keys:
            continue
        row = deleted_by_key.get((roomid, sid))
        if row is not None:
            row.is_deleted = 0
            revived += 1
        else:
            db.add(RoomBinding(roomid=roomid, target_type=RoomBinding.TARGET_STAFF, target_id=sid))
            inserted += 1
    await db.flush()

    # 3) 回填 Room.owner 派生快照：恰单人绑定回填，多人/部门（本迁移无部门）多人置空
    bindings_by_room: Dict[str, Set[int]] = {}
    for roomid, sid in targets:
        bindings_by_room.setdefault(roomid, set()).add(sid)
    staff_by_id: Dict[int, Staff] = {}
    staff_ids_all = {sid for _rid, sid in targets}
    if staff_ids_all:
        staff_by_id = {
            s.id: s
            for s in (
                (await db.execute(select(Staff).where(Staff.id.in_(staff_ids_all), Staff.is_deleted == 0)))
                .scalars()
                .all()
            )
        }
    rooms_by_id = {r.roomid: r for r in (await db.execute(select(Room))).scalars().all()} if bindings_by_room else {}
    owner_set = owner_cleared = 0
    for roomid, sids in bindings_by_room.items():
        room = rooms_by_id.get(roomid)
        if room is None:
            continue
        if len(sids) == 1:
            staff = staff_by_id.get(next(iter(sids)))
            if staff is None:
                continue
            if (room.owner_staff_id, room.owner_wx_user_id, room.owner_name) != (
                staff.id,
                staff.wx_user_id,
                staff.name,
            ):
                room.owner_staff_id = staff.id
                room.owner_wx_user_id = staff.wx_user_id
                room.owner_name = staff.name
                owner_set += 1
        else:
            if room.owner_staff_id is not None:
                room.owner_staff_id = None
                room.owner_wx_user_id = None
                room.owner_name = None
                owner_cleared += 1
    await db.flush()

    summary = {
        "implicit_groups": implicit_count,
        "explicit_groups": explicit_count,
        "target_bindings": len(targets),
        "inserted": inserted,
        "revived": revived,
        "unchanged": len(active_keys & targets),
        "owner_snapshots_set": owner_set,
        "owner_snapshots_cleared": owner_cleared,
    }
    return summary


async def main() -> None:
    """执行迁移并输出对账汇总。"""
    async with AsyncSessionLocal() as db:
        summary = await migrate_bindings(db)
        await db.commit()
    logger.info(f"绑定迁移完成: {summary}")
    print(f"迁移对账: {summary}")


if __name__ == "__main__":
    asyncio.run(main())
