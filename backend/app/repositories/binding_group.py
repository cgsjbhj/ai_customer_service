#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_group.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组聚合根仓储 — 配对口径的权威数据来源（resolve_responders）+ owner 隐式组维护

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_group import BindingGroup, BindingGroupMember, BindingGroupRoom
from app.models.room import Room
from app.models.staff import Staff
from app.repositories.base import BaseRepository

MODE_AUTO = "auto"
MODE_EXCLUSIVE = "exclusive"
MODE_SHARED = "shared"
TIME_SLOT_ALL = "all"


@dataclass
class ResponderResolution:
    """
    单个群的配对口径解析结果。

    :ivar responder_wx_user_ids: 有效回复人 wx_user_id 集合
    :ivar mode: 负责模式 exclusive / shared
    :ivar responder_staff_ids: 对应的有效回复人员工 ID 集合（独占未回复归个人用）
    """

    responder_wx_user_ids: Set[str]
    mode: str
    responder_staff_ids: Set[int]


class BindingGroupRepository(BaseRepository[BindingGroup]):
    """绑定组聚合根仓储：配对口径解析、owner 隐式组维护、聚合存取。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=BindingGroup, db=db)

    async def resolve_responders(self, roomids: List[str], time_slot: str) -> Dict[str, ResponderResolution]:
        """
        解析 roomid → ResponderResolution(有效回复人集合, 负责模式)。

        规则：
        - 命中 ``time_slot ∈ {time_slot, 'all'}`` 且 active 未删的绑定组；
        - 同一群多个组取成员并集；
        - mode：任一命中组显式(非 auto)→ 取显式(含 shared 则 shared)；否则按并集人数派生
          (1=exclusive，≥2=shared)；
        - 无任何成员的群不出现在结果中。

        :param roomids: 报告涉及的群 ID 列表
        :type roomids: List[str]
        :param time_slot: 报告时段 day / evening / night
        :type time_slot: str
        :return: roomid → 解析结果（仅含非空集合的群）
        :rtype: Dict[str, ResponderResolution]
        """
        if not roomids:
            return {}
        # 1) 命中的 (group_id, mode, roomid)
        grp_rows = (
            await self.db.execute(
                select(BindingGroup.id, BindingGroup.mode, BindingGroupRoom.roomid)
                .join(
                    BindingGroupRoom,
                    BindingGroupRoom.binding_group_id == BindingGroup.id,
                )
                .where(
                    BindingGroup.is_active.is_(True),
                    BindingGroup.is_deleted == 0,
                    BindingGroup.time_slot.in_([time_slot, TIME_SLOT_ALL]),
                    BindingGroupRoom.is_deleted == 0,
                    BindingGroupRoom.roomid.in_(roomids),
                )
            )
        ).all()
        if not grp_rows:
            return {}
        group_ids = list({row[0] for row in grp_rows})

        # 2) group_id → 成员 (staff_id, wx_user_id) 集合（仅在职员工）
        member_rows = (
            await self.db.execute(
                select(BindingGroupMember.binding_group_id, Staff.id, Staff.wx_user_id)
                .join(Staff, Staff.id == BindingGroupMember.staff_id)
                .where(
                    BindingGroupMember.binding_group_id.in_(group_ids),
                    BindingGroupMember.is_deleted == 0,
                    Staff.is_active.is_(True),
                    Staff.is_deleted == 0,
                )
            )
        ).all()
        members_by_group: Dict[int, Set[Tuple[int, str]]] = {}
        for gid, sid, uid in member_rows:
            if uid:
                members_by_group.setdefault(gid, set()).add((sid, uid))

        # 3) 按 roomid 聚合并集 + 派生 mode
        room_groups: Dict[str, List[Tuple[int, str]]] = {}
        for gid, mode, roomid in grp_rows:
            room_groups.setdefault(roomid, []).append((gid, mode))

        result: Dict[str, ResponderResolution] = {}
        for roomid, gms in room_groups.items():
            union_pairs: Set[Tuple[int, str]] = set()
            explicit_modes: Set[str] = set()
            for gid, mode in gms:
                union_pairs |= members_by_group.get(gid, set())
                if mode != MODE_AUTO:
                    explicit_modes.add(mode)
            union_uids = {uid for _sid, uid in union_pairs}
            if not union_uids:
                continue
            union_sids = {sid for sid, _uid in union_pairs}
            if explicit_modes:
                mode_val = MODE_SHARED if MODE_SHARED in explicit_modes else MODE_EXCLUSIVE
            else:
                mode_val = MODE_SHARED if len(union_uids) >= 2 else MODE_EXCLUSIVE
            result[roomid] = ResponderResolution(
                responder_wx_user_ids=union_uids,
                mode=mode_val,
                responder_staff_ids=union_sids,
            )
        return result

    async def ensure_owner_binding(self, roomid: str, staff_id: Optional[int]) -> Optional[BindingGroup]:
        """
        维护 owner 隐式绑定组（time_slot=all, exclusive, 含 1 群 1 人）。

        - staff_id 非空：upsert 名为 ``owner:{roomid}`` 的隐式组，成员重置为 {staff_id}、群重置为 {roomid}；
        - staff_id 为空：逻辑删除该隐式组（清除负责人）。

        :param roomid: 群 ID
        :type roomid: str
        :param staff_id: 负责人员工 ID，None 表示清除
        :type staff_id: Optional[int]
        :return: 受影响的绑定组（清除且原本不存在时为 None）
        :rtype: Optional[BindingGroup]
        """
        name = f"owner:{roomid}"
        existing = await self._get_by_name(name)
        if staff_id is None:
            if existing is not None and existing.is_deleted == 0:
                existing.is_active = False
                existing.is_deleted = 1
                await self.db.flush()
            return existing
        if existing is None:
            existing = BindingGroup(name=name, time_slot=TIME_SLOT_ALL, mode=MODE_EXCLUSIVE, is_active=True)
            self.db.add(existing)
            await self.db.flush()
        else:
            existing.is_active = True
            existing.is_deleted = 0
            existing.mode = MODE_EXCLUSIVE
            existing.time_slot = TIME_SLOT_ALL
            await self.db.flush()
        await self._reset_group_members(existing.id, [staff_id])
        await self._reset_group_rooms(existing.id, [roomid])
        await self.db.flush()
        return existing

    async def apply_owner_bindings_bulk(
        self,
        binds: List[Tuple[str, int]],
        clears: List[str],
    ) -> None:
        """
        批量维护 owner 隐式绑定组（导入专用）。语义与 :meth:`ensure_owner_binding` 一致,
        但把逐行多次往返合并为全量仅 3~8 次往返, 避免大文件导入超过前端 15s 超时。

        - binds: [(roomid, staff_id)] 绑定/刷新的群 → upsert ``owner:{roomid}`` 隐式组,
          重置成员={staff_id}、群={roomid}, mode=exclusive/time_slot=all/激活;
        - clears: [roomid] 清除绑定的群 → 软删 ``owner:{roomid}`` 隐式组。

        :param binds: 绑定对列表 (roomid 唯一)
        :type binds: List[Tuple[str, int]]
        :param clears: 清除 roomid 列表
        :type clears: List[str]
        :return: None
        :rtype: None
        """
        if not binds and not clears:
            return
        names = {f"owner:{rid}" for rid, _ in binds} | {f"owner:{rid}" for rid in clears}
        existing = (await self.db.execute(select(BindingGroup).where(BindingGroup.name.in_(names)))).scalars().all()
        by_name: Dict[str, List[BindingGroup]] = {}
        for g in existing:
            by_name.setdefault(g.name, []).append(g)

        # 1) 清除: 同名隐式组全部软删
        for rid in clears:
            for g in by_name.get(f"owner:{rid}", []):
                g.is_active = False
                g.is_deleted = 1

        # 2) 绑定: 选定目标组 (未删优先、id 最小, 同 _get_by_name 口径), 缺则新建并激活
        bind_groups: List[BindingGroup] = []
        for rid, staff_id in binds:
            name = f"owner:{rid}"
            cands = sorted(by_name.get(name, []), key=lambda g: (g.is_deleted, g.id))
            group = cands[0] if cands else None
            if group is None:
                group = BindingGroup(
                    name=name,
                    time_slot=TIME_SLOT_ALL,
                    mode=MODE_EXCLUSIVE,
                    is_active=True,
                )
                self.db.add(group)
                by_name.setdefault(name, []).append(group)
            else:
                group.is_active = True
                group.is_deleted = 0
                group.mode = MODE_EXCLUSIVE
                group.time_slot = TIME_SLOT_ALL
            bind_groups.append(group)
        await self.db.flush()  # 取新建组 id

        # 3) 批量校正成员/群链接 (各一次查询), 复用 _reset 语义: 软删多余、复活/补齐目标
        group_ids = [g.id for g in bind_groups]
        members_by_gid: Dict[int, List[BindingGroupMember]] = {}
        links_by_gid: Dict[int, List[BindingGroupRoom]] = {}
        if group_ids:
            for m in (
                (
                    await self.db.execute(
                        select(BindingGroupMember).where(BindingGroupMember.binding_group_id.in_(group_ids))
                    )
                )
                .scalars()
                .all()
            ):
                members_by_gid.setdefault(m.binding_group_id, []).append(m)
            for link in (
                (
                    await self.db.execute(
                        select(BindingGroupRoom).where(BindingGroupRoom.binding_group_id.in_(group_ids))
                    )
                )
                .scalars()
                .all()
            ):
                links_by_gid.setdefault(link.binding_group_id, []).append(link)
        for (rid, staff_id), group in zip(binds, bind_groups):
            # 成员重置为 {staff_id}
            found_member = False
            for m in members_by_gid.get(group.id, []):
                if m.staff_id == staff_id:
                    m.is_deleted = 0
                    found_member = True
                else:
                    m.is_deleted = 1
            if not found_member:
                self.db.add(BindingGroupMember(binding_group_id=group.id, staff_id=staff_id))
            # 群链接重置为 {roomid}
            found_link = False
            for link in links_by_gid.get(group.id, []):
                if link.roomid == rid:
                    link.is_deleted = 0
                    found_link = True
                else:
                    link.is_deleted = 1
            if not found_link:
                self.db.add(BindingGroupRoom(binding_group_id=group.id, roomid=rid))
        await self.db.flush()
        return

    async def save_aggregate(
        self,
        group_id: Optional[int],
        name: str,
        time_slot: str,
        mode: str,
        is_active: bool,
        staff_ids: List[int],
        roomids: List[str],
    ) -> Optional[BindingGroup]:
        """
        upsert 绑定组并全量替换成员/群（聚合根一致性）。

        :param group_id: 组 ID，None 表示新建
        :return: 绑定组；group_id 非空但不存在时返回 None
        :rtype: Optional[BindingGroup]
        """
        if group_id is None:
            group = BindingGroup(name=name, time_slot=time_slot, mode=mode, is_active=is_active)
            self.db.add(group)
            await self.db.flush()
        else:
            group = await self.get_by_id(group_id)
            if group is None:
                return None
            group.name = name
            group.time_slot = time_slot
            group.mode = mode
            group.is_active = is_active
            await self.db.flush()
        await self._reset_group_members(group.id, staff_ids)
        await self._reset_group_rooms(group.id, roomids)
        await self.db.flush()
        return group

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        time_slot: Optional[str] = None,
    ) -> Tuple[List[BindingGroup], int]:
        """
        分页列表（含逻辑删除过滤）。

        :return: (绑定组列表, 总数)
        :rtype: Tuple[List[BindingGroup], int]
        """
        conditions = [BindingGroup.is_deleted == 0]
        if keyword:
            conditions.append(BindingGroup.name.ilike(f"%{keyword}%"))
        if time_slot:
            conditions.append(BindingGroup.time_slot == time_slot)
        total = (await self.db.execute(select(func.count()).select_from(BindingGroup).where(*conditions))).scalar() or 0
        result = await self.db.execute(
            select(BindingGroup)
            .where(*conditions)
            .order_by(BindingGroup.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total)

    async def counts_for(self, group_ids: List[int]) -> Dict[int, Dict[str, int]]:
        """
        批量查询组的成员数/群数（仅未删）。

        :return: group_id → {member_count, room_count}
        :rtype: Dict[int, Dict[str, int]]
        """
        result: Dict[int, Dict[str, int]] = {gid: {"member_count": 0, "room_count": 0} for gid in group_ids}
        if not group_ids:
            return result
        member_rows = (
            await self.db.execute(
                select(BindingGroupMember.binding_group_id, func.count())
                .where(
                    BindingGroupMember.binding_group_id.in_(group_ids),
                    BindingGroupMember.is_deleted == 0,
                )
                .group_by(BindingGroupMember.binding_group_id)
            )
        ).all()
        for gid, cnt in member_rows:
            result[gid]["member_count"] = int(cnt)
        room_rows = (
            await self.db.execute(
                select(BindingGroupRoom.binding_group_id, func.count())
                .where(
                    BindingGroupRoom.binding_group_id.in_(group_ids),
                    BindingGroupRoom.is_deleted == 0,
                )
                .group_by(BindingGroupRoom.binding_group_id)
            )
        ).all()
        for gid, cnt in room_rows:
            result[gid]["room_count"] = int(cnt)
        return result

    async def list_members(self, group_id: int) -> List[Dict[str, Any]]:
        """组成员（join staff 取姓名/wx_user_id，仅未删在职，与 resolve_responders 口径一致）。"""
        rows = (
            await self.db.execute(
                select(Staff.id, Staff.name, Staff.wx_user_id)
                .join(BindingGroupMember, BindingGroupMember.staff_id == Staff.id)
                .where(
                    BindingGroupMember.binding_group_id == group_id,
                    BindingGroupMember.is_deleted == 0,
                    Staff.is_deleted == 0,
                    Staff.is_active.is_(True),
                )
            )
        ).all()
        return [{"staff_id": r[0], "staff_name": r[1], "wx_user_id": r[2]} for r in rows]

    async def list_rooms(self, group_id: int) -> List[Dict[str, Any]]:
        """组群（left join rooms 取群名，群可能未注册）。"""
        rows = (
            await self.db.execute(
                select(BindingGroupRoom.roomid, Room.room_name)
                .outerjoin(Room, Room.roomid == BindingGroupRoom.roomid)
                .where(
                    BindingGroupRoom.binding_group_id == group_id,
                    BindingGroupRoom.is_deleted == 0,
                )
            )
        ).all()
        return [{"roomid": r[0], "room_name": r[1]} for r in rows]

    async def _get_by_name(self, name: str) -> Optional[BindingGroup]:
        """按名称查询绑定组（含已删，便于隐式组复用；历史重名时取未删的最早一条，不再因多行报错）。"""
        result = await self.db.execute(
            select(BindingGroup)
            .where(BindingGroup.name == name)
            .order_by(BindingGroup.is_deleted.asc(), BindingGroup.id.asc())
            .limit(1)
        )
        return result.scalars().first()

    async def _reset_group_members(self, group_id: int, staff_ids: List[int]) -> None:
        """将组的有效成员重置为 staff_ids（逻辑删除多余、复活/新增缺失）。"""
        existing = (
            (
                await self.db.execute(
                    select(BindingGroupMember).where(
                        BindingGroupMember.binding_group_id == group_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        keep = set(staff_ids)
        for m in existing:
            if m.staff_id not in keep:
                m.is_deleted = 1
            else:
                m.is_deleted = 0
        for sid in staff_ids:
            match = next((m for m in existing if m.staff_id == sid), None)
            if match is None:
                self.db.add(BindingGroupMember(binding_group_id=group_id, staff_id=sid))

    async def _reset_group_rooms(self, group_id: int, roomids: List[str]) -> None:
        """将组的有效群重置为 roomids（逻辑删除多余、复活/新增缺失）。"""
        existing = (
            (
                await self.db.execute(
                    select(BindingGroupRoom).where(
                        BindingGroupRoom.binding_group_id == group_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        keep = set(roomids)
        for r in existing:
            if r.roomid not in keep:
                r.is_deleted = 1
            else:
                r.is_deleted = 0
        for rid in roomids:
            match = next((r for r in existing if r.roomid == rid), None)
            if match is None:
                self.db.add(BindingGroupRoom(binding_group_id=group_id, roomid=rid))
