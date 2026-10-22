#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_binding.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 统一群绑定仓储 — 配对口径解析（resolve_responders，部门实时展开）+ 绑定集合全量替换

from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room_binding import RoomBinding
from app.models.staff import Staff
from app.repositories.base import BaseRepository
from app.repositories.binding_group import (
    MODE_EXCLUSIVE,
    MODE_SHARED,
    ResponderResolution,
)


class RoomBindingRepository(BaseRepository[RoomBinding]):
    """统一群绑定仓储：配对口径解析（unified 源）、绑定集合维护。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=RoomBinding, db=db)

    async def resolve_responders(self, roomids: List[str]) -> Dict[str, ResponderResolution]:
        """
        解析 roomid → ResponderResolution(有效回复人集合, 负责模式)。

        规则：
        - 取 roomids 的全部未删绑定行；员工绑定直接取在职员工 wx_user_id，
          部门绑定按查询时实时展开为该部门在职成员（无快照，成员增减即时生效）；
        - 同一群全部绑定目标取并集；
        - mode：并集 1 人且无部门绑定=exclusive，≥2 人或含部门绑定=shared；
        - 无有效成员的群不出现在结果中。

        :param roomids: 报告涉及的群 ID 列表
        :type roomids: List[str]
        :return: roomid → 解析结果（仅含非空回复人集合的群）
        :rtype: Dict[str, ResponderResolution]
        """
        if not roomids:
            return {}
        binding_rows = (
            (
                await self.db.execute(
                    select(RoomBinding).where(
                        RoomBinding.roomid.in_(roomids),
                        RoomBinding.is_deleted == 0,
                    )
                )
            )
            .scalars()
            .all()
        )
        if not binding_rows:
            return {}

        staff_ids = {b.target_id for b in binding_rows if b.target_type == RoomBinding.TARGET_STAFF}
        dept_ids = {b.target_id for b in binding_rows if b.target_type == RoomBinding.TARGET_DEPARTMENT}

        # 员工绑定 → (staff_id, wx_user_id)；部门绑定 → 部门在职成员 (staff_id, wx_user_id)（实时展开）
        staff_pairs: Set[Tuple[int, str]] = set()
        if staff_ids:
            rows = (
                await self.db.execute(
                    select(Staff.id, Staff.wx_user_id).where(
                        Staff.id.in_(staff_ids),
                        Staff.is_active.is_(True),
                        Staff.is_deleted == 0,
                    )
                )
            ).all()
            staff_pairs = {(sid, uid) for sid, uid in rows if uid}
        dept_member_pairs: Dict[int, Set[Tuple[int, str]]] = {}
        if dept_ids:
            rows = (
                await self.db.execute(
                    select(Staff.department_id, Staff.id, Staff.wx_user_id).where(
                        Staff.department_id.in_(dept_ids),
                        Staff.is_active.is_(True),
                        Staff.is_deleted == 0,
                    )
                )
            ).all()
            for dept_id, sid, uid in rows:
                if uid:
                    dept_member_pairs.setdefault(dept_id, set()).add((sid, uid))

        result: Dict[str, ResponderResolution] = {}
        rooms_bindings: Dict[str, List[RoomBinding]] = {}
        for b in binding_rows:
            rooms_bindings.setdefault(b.roomid, []).append(b)
        for roomid, bindings in rooms_bindings.items():
            union_pairs: Set[Tuple[int, str]] = set()
            has_department = False
            for b in bindings:
                if b.target_type == RoomBinding.TARGET_STAFF:
                    pair = next(((sid, uid) for sid, uid in staff_pairs if sid == b.target_id), None)
                    if pair is not None:
                        union_pairs.add(pair)
                else:
                    has_department = True
                    union_pairs |= dept_member_pairs.get(b.target_id, set())
            if not union_pairs:
                continue
            union_uids = {uid for _sid, uid in union_pairs}
            union_sids = {sid for sid, _uid in union_pairs}
            mode_val = MODE_SHARED if (has_department or len(union_uids) >= 2) else MODE_EXCLUSIVE
            result[roomid] = ResponderResolution(
                responder_wx_user_ids=union_uids,
                mode=mode_val,
                responder_staff_ids=union_sids,
            )
        return result

    async def replace_room_bindings(
        self,
        roomid: str,
        staff_ids: List[int],
        department_ids: Optional[List[int]] = None,
    ) -> None:
        """
        将群的有效绑定集合全量替换为指定员工 + 部门（逻辑删除多余、复活/新增缺失）。

        :param roomid: 企微群聊 ID
        :type roomid: str
        :param staff_ids: 员工 ID 列表
        :type staff_ids: List[int]
        :param department_ids: 部门 ID 列表，默认空
        :type department_ids: Optional[List[int]]
        :return: None
        :rtype: None
        """
        targets = {(RoomBinding.TARGET_STAFF, sid) for sid in staff_ids} | {
            (RoomBinding.TARGET_DEPARTMENT, did) for did in (department_ids or [])
        }
        existing = (await self.db.execute(select(RoomBinding).where(RoomBinding.roomid == roomid))).scalars().all()
        for row in existing:
            row.is_deleted = 0 if (row.target_type, row.target_id) in targets else 1
        existing_keys = {(row.target_type, row.target_id) for row in existing}
        for target_type, target_id in sorted(targets - existing_keys):
            self.db.add(RoomBinding(roomid=roomid, target_type=target_type, target_id=target_id))
        await self.db.flush()

    async def list_room_bindings(self, roomid: str) -> List[RoomBinding]:
        """
        查询群的有效绑定行（按 target_type/target_id 排序，仅未删）。

        :param roomid: 企微群聊 ID
        :type roomid: str
        :return: 绑定行列表
        :rtype: List[RoomBinding]
        """
        rows = (
            (
                await self.db.execute(
                    select(RoomBinding)
                    .where(RoomBinding.roomid == roomid, RoomBinding.is_deleted == 0)
                    .order_by(RoomBinding.target_type.asc(), RoomBinding.target_id.asc())
                )
            )
            .scalars()
            .all()
        )
        return list(rows)

    async def list_active_roomids(self) -> Set[str]:
        """
        查询全部有有效绑定的群 ID 集合（绑定覆盖率治理用）。

        :return: 有绑定群 roomid 集合
        :rtype: Set[str]
        """
        rows = (await self.db.execute(select(RoomBinding.roomid).where(RoomBinding.is_deleted == 0))).all()
        return {row[0] for row in rows}

    async def bulk_replace_owner_bindings(
        self,
        binds: List[Tuple[str, int]],
        clears: List[str],
    ) -> None:
        """
        批量维护单人绑定（导入专用，语义与 replace_room_bindings(roomid, [staff_id]) 一致）。

        - binds: [(roomid, staff_id)] 绑定/刷新的群 → 该群绑定集合整体替换为该单人；
        - clears: [roomid] 清除绑定的群 → 该群全部绑定行逻辑删除。

        :param binds: 绑定对列表（roomid 唯一）
        :type binds: List[Tuple[str, int]]
        :param clears: 清除 roomid 列表
        :type clears: List[str]
        :return: None
        :rtype: None
        """
        for roomid, staff_id in binds:
            await self.replace_room_bindings(roomid, [staff_id])
        for roomid in clears:
            await self.replace_room_bindings(roomid, [])
