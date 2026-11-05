#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_implementation_group_service.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组 Service/Repository 单测 — 成员全量替换、跨部门编组、非法成员、名称唯一、
#        一人多组归属映射、逻辑删除（spec: implementation-group）

from typing import Optional

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.department import Department
from app.models.staff import Staff
from app.repositories.implementation_group import ImplementationGroupRepository
from app.schemas.implementation_group import ImplementationGroupCreate, ImplementationGroupUpdate
from app.services import implementation_group_service


async def _add_staff(db: AsyncSession, wx: str, name: str, department_id: Optional[int] = None) -> Staff:
    """预置员工（可指定部门）。"""
    staff = Staff(wx_user_id=wx, name=name, department_id=department_id)
    db.add(staff)
    await db.flush()
    return staff


async def _add_departments(db: AsyncSession) -> tuple:
    """预置两个部门（验证跨部门编组）。"""
    d1 = Department(name="销售部")
    d2 = Department(name="研发部")
    db.add_all([d1, d2])
    await db.flush()
    return d1, d2


async def test_create_group_with_cross_department_members(db_session: AsyncSession) -> None:
    """创建实施组：成员可跨部门，创建后成员明细可查。"""
    d1, d2 = await _add_departments(db_session)
    s1 = await _add_staff(db_session, "wx_sales", "销售甲", d1.id)
    s2 = await _add_staff(db_session, "wx_dev", "研发乙", d2.id)

    group, members = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="实施一组", staff_ids=[s1.id, s2.id])
    )
    assert group.id > 0
    assert sorted(m.wx_user_id for m in members) == ["wx_dev", "wx_sales"]


async def test_replace_members_idempotent(db_session: AsyncSession) -> None:
    """成员全量替换：B 被移除、C 加入，重复保存结果幂等。"""
    s1 = await _add_staff(db_session, "wx_a", "甲")
    s2 = await _add_staff(db_session, "wx_b", "乙")
    s3 = await _add_staff(db_session, "wx_c", "丙")

    group, _ = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="实施二组", staff_ids=[s1.id, s2.id])
    )
    _, members = await implementation_group_service.update_group(
        db_session, ImplementationGroupUpdate(id=group.id, staff_ids=[s1.id, s3.id])
    )
    assert sorted(m.wx_user_id for m in members) == ["wx_a", "wx_c"]

    # 幂等：再次全量替换为相同集合，成员不变
    _, members_again = await implementation_group_service.update_group(
        db_session, ImplementationGroupUpdate(id=group.id, staff_ids=[s1.id, s3.id])
    )
    assert sorted(m.wx_user_id for m in members_again) == ["wx_a", "wx_c"]


async def test_invalid_member_rejected(db_session: AsyncSession) -> None:
    """成员含不存在/已删除员工：整体拒绝、不落库。"""
    s1 = await _add_staff(db_session, "wx_ok", "合法员工")
    with pytest.raises(AppException) as exc_info:
        await implementation_group_service.create_group(
            db_session, ImplementationGroupCreate(name="实施三组", staff_ids=[s1.id, 999999])
        )
    assert "不存在或已删除" in str(exc_info.value.message)
    repo = ImplementationGroupRepository(db_session)
    assert await repo.get_by_name("实施三组") is None


async def test_duplicate_name_rejected(db_session: AsyncSession) -> None:
    """组名唯一：重名返回业务错误。"""
    s1 = await _add_staff(db_session, "wx_dup", "员工")
    await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="唯一组", staff_ids=[s1.id])
    )
    with pytest.raises(AppException):
        await implementation_group_service.create_group(
            db_session, ImplementationGroupCreate(name="唯一组", staff_ids=[s1.id])
        )


async def test_multi_group_membership_mapping(db_session: AsyncSession) -> None:
    """一人多组：归属映射返回其全部启用组；删除的组不参与。"""
    s1 = await _add_staff(db_session, "wx_multi", "多组成员")
    g1, _ = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="组A", staff_ids=[s1.id])
    )
    g2, _ = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="组B", staff_ids=[s1.id])
    )
    g3, _ = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="组C", staff_ids=[s1.id])
    )
    await implementation_group_service.delete_group(db_session, g3.id)

    mapping = await ImplementationGroupRepository(db_session).map_groups_by_wx_user_ids(["wx_multi"])
    assert [(gid, name) for gid, name in mapping["wx_multi"]] == [(g1.id, "组A"), (g2.id, "组B")]


async def test_delete_group(db_session: AsyncSession) -> None:
    """逻辑删除后列表不可见、成员映射失效。"""
    s1 = await _add_staff(db_session, "wx_del", "删除组成员")
    group, _ = await implementation_group_service.create_group(
        db_session, ImplementationGroupCreate(name="待删组", staff_ids=[s1.id])
    )
    await implementation_group_service.delete_group(db_session, group.id)

    items, total = await implementation_group_service.list_groups(db_session, page=1, page_size=10)
    assert total == 0
    mapping = await ImplementationGroupRepository(db_session).map_groups_by_wx_user_ids(["wx_del"])
    assert mapping == {}
