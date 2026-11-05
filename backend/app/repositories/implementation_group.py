#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: implementation_group.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组 Repository — 分页/成员明细/成员全量替换/报告侧 wx→组映射

from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.implementation_group import ImplementationGroup, ImplementationGroupMember
from app.models.staff import Staff
from app.repositories.base import BaseRepository


class ImplementationGroupRepository(BaseRepository[ImplementationGroup]):
    """实施组数据访问层。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=ImplementationGroup, db=db)

    async def get_by_name(self, name: str) -> Optional[ImplementationGroup]:
        """
        按名称查询（含已逻辑删除，用于唯一性校验）。

        :param name: 实施组名称
        :return: 实施组或 None
        :rtype: Optional[ImplementationGroup]
        """
        result = await self.db.execute(select(ImplementationGroup).where(ImplementationGroup.name == name))
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Tuple[List[Tuple[ImplementationGroup, List[Staff]]], int]:
        """
        分页查询有效实施组，每组附带成员明细（在职员工）。

        :param page: 页码
        :param page_size: 每页条数
        :param keyword: 关键字（组名）
        :param is_active: 启停过滤
        :return: ([(实施组, 成员列表)], 总数)
        :rtype: Tuple[List[Tuple[ImplementationGroup, List[Staff]]], int]
        """
        conditions = [ImplementationGroup.is_deleted == 0]
        if keyword:
            conditions.append(ImplementationGroup.name.ilike(f"%{keyword}%"))
        if is_active is not None:
            conditions.append(ImplementationGroup.is_active == is_active)
        total = (
            await self.db.execute(select(func.count()).select_from(ImplementationGroup).where(*conditions))
        ).scalar() or 0
        groups = list(
            (
                await self.db.execute(
                    select(ImplementationGroup)
                    .where(*conditions)
                    .order_by(ImplementationGroup.id.asc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        members_by_group = await self._members_by_group_ids([g.id for g in groups])
        return [(g, members_by_group.get(g.id, [])) for g in groups], int(total)

    async def get_with_members(self, group_id: int) -> Optional[Tuple[ImplementationGroup, List[Staff]]]:
        """
        查询单个有效实施组及其成员明细。

        :param group_id: 实施组 ID
        :return: (实施组, 成员列表) 或 None
        :rtype: Optional[Tuple[ImplementationGroup, List[Staff]]]
        """
        group = await self.get_by_id(group_id)
        if group is None:
            return None
        members_by_group = await self._members_by_group_ids([group.id])
        return group, members_by_group.get(group.id, [])

    async def replace_members(self, group_id: int, staff_ids: List[int]) -> None:
        """
        全量替换组成员（物理替换关联行，幂等）。

        :param group_id: 实施组 ID
        :param staff_ids: 员工 ID 列表
        :return: None
        :rtype: None
        """
        await self.db.execute(
            delete(ImplementationGroupMember).where(ImplementationGroupMember.implementation_group_id == group_id)
        )
        for staff_id in staff_ids:
            self.db.add(ImplementationGroupMember(implementation_group_id=group_id, staff_id=staff_id))

    async def validate_staff_ids(self, staff_ids: List[int]) -> List[int]:
        """
        校验员工 ID 集合，返回不存在/已删除的 ID（空列表 = 全部合法）。

        :param staff_ids: 员工 ID 列表
        :return: 非法 ID 列表
        :rtype: List[int]
        """
        if not staff_ids:
            return []
        rows = await self.db.execute(select(Staff.id).where(Staff.id.in_(staff_ids), Staff.is_deleted == 0))
        valid = {row[0] for row in rows.all()}
        return sorted(set(staff_ids) - valid)

    async def map_groups_by_wx_user_ids(self, wx_user_ids: List[str]) -> Dict[str, List[Tuple[int, str]]]:
        """
        报告侧归属映射：wx_user_id → 所在启用实施组列表 [(group_id, group_name)]（一人多组）。

        :param wx_user_ids: 员工企微 userid 列表
        :return: wx_user_id → 组列表映射
        :rtype: Dict[str, List[Tuple[int, str]]]
        """
        if not wx_user_ids:
            return {}
        result = await self.db.execute(
            select(Staff.wx_user_id, ImplementationGroup.id, ImplementationGroup.name)
            .join(
                ImplementationGroupMember,
                (ImplementationGroupMember.staff_id == Staff.id) & (ImplementationGroupMember.is_deleted == 0),
            )
            .join(
                ImplementationGroup,
                (ImplementationGroup.id == ImplementationGroupMember.implementation_group_id)
                & (ImplementationGroup.is_deleted == 0)
                & (ImplementationGroup.is_active.is_(True)),
            )
            .where(Staff.is_deleted == 0, Staff.wx_user_id.in_(wx_user_ids))
            .order_by(ImplementationGroup.id.asc())
        )
        mapping: Dict[str, List[Tuple[int, str]]] = {}
        for wx, group_id, group_name in result.all():
            mapping.setdefault(wx, []).append((group_id, group_name))
        return mapping

    async def list_active_with_members(self) -> List[Tuple[ImplementationGroup, List[Staff]]]:
        """
        全部启用实施组及成员（报告组装用）。

        :return: [(实施组, 成员列表)]
        :rtype: List[Tuple[ImplementationGroup, List[Staff]]]
        """
        groups = list(
            (
                await self.db.execute(
                    select(ImplementationGroup)
                    .where(ImplementationGroup.is_deleted == 0, ImplementationGroup.is_active.is_(True))
                    .order_by(ImplementationGroup.id.asc())
                )
            )
            .scalars()
            .all()
        )
        members_by_group = await self._members_by_group_ids([g.id for g in groups])
        return [(g, members_by_group.get(g.id, [])) for g in groups]

    async def _members_by_group_ids(self, group_ids: List[int]) -> Dict[int, List[Staff]]:
        """
        批量查询各组成员（在职员工，按 id 排序）。

        :param group_ids: 实施组 ID 列表
        :return: group_id → 成员列表
        :rtype: Dict[int, List[Staff]]
        """
        if not group_ids:
            return {}
        result = await self.db.execute(
            select(ImplementationGroupMember.implementation_group_id, Staff)
            .join(Staff, (Staff.id == ImplementationGroupMember.staff_id) & (Staff.is_deleted == 0))
            .where(
                ImplementationGroupMember.is_deleted == 0,
                ImplementationGroupMember.implementation_group_id.in_(group_ids),
            )
            .order_by(Staff.id.asc())
        )
        mapping: Dict[int, List[Staff]] = {}
        for group_id, staff in result.all():
            mapping.setdefault(group_id, []).append(staff)
        return mapping
