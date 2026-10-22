#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_room_bindings_api.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 统一群绑定端点集成测试（保存全量替换/查询含部门成员预览/清空/非法目标/未知群）

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.room import Room
from app.models.staff import Staff


async def _ids(db_session: AsyncSession) -> tuple:
    """取种子数据的部门 ID 与直绑员工 ID。"""
    dept_id = (await db_session.execute(select(Department.id))).scalars().first()
    staff_id = (await db_session.execute(select(Staff.id).where(Staff.wx_user_id == "wx_b"))).scalars().first()
    return dept_id, staff_id


async def _seed(db_session: AsyncSession) -> None:
    """预置部门/员工/群。"""
    dept = Department(name="客服部")
    db_session.add(dept)
    await db_session.flush()
    db_session.add_all(
        [
            Staff(wx_user_id="wx_x", name="部员小王", department_id=dept.id),
            Staff(wx_user_id="wx_y", name="部员小李", department_id=dept.id),
            Staff(wx_user_id="wx_b", name="直绑员工"),
            Room(roomid="r1", room_name="绑定测试群"),
        ]
    )
    await db_session.commit()


async def test_room_bindings_save_get_clear(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    保存（员工+部门混合，全量替换）→ 查询（部门成员预览）→ 清空。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    await _seed(db_session)
    dept_id, direct_staff_id = await _ids(db_session)

    # 1) 保存混合绑定
    resp = await auth_client.post(
        "/rooms/bindings/save",
        json={"roomid": "r1", "staff_ids": [direct_staff_id], "department_ids": [dept_id]},
    )
    assert resp.status_code == 200, resp.text
    room = resp.json()["data"]
    assert room["owner_staff_id"] is None  # 混合绑定不回填 owner 快照

    # 2) 查询明细：员工绑定 + 部门绑定（含在职成员预览）
    resp = await auth_client.post("/rooms/bindings/get", json={"roomid": "r1"})
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    by_type = {item["target_type"]: item for item in items}
    assert by_type["staff"]["target_name"] == "直绑员工"
    assert by_type["staff"]["members"] == []
    assert by_type["department"]["target_name"] == "客服部"
    assert {m["wx_user_id"] for m in by_type["department"]["members"]} == {"wx_x", "wx_y"}

    # 3) 替换为单人 → owner 快照回填
    resp = await auth_client.post(
        "/rooms/bindings/save",
        json={"roomid": "r1", "staff_ids": [direct_staff_id], "department_ids": []},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["owner_staff_id"] == direct_staff_id

    resp = await auth_client.post("/rooms/bindings/get", json={"roomid": "r1"})
    assert [item["target_type"] for item in resp.json()["data"]["items"]] == ["staff"]

    # 4) 清空
    resp = await auth_client.post("/rooms/bindings/clear", json={"roomid": "r1"})
    assert resp.status_code == 200
    resp = await auth_client.post("/rooms/bindings/get", json={"roomid": "r1"})
    assert resp.json()["data"]["items"] == []


async def test_room_bindings_save_rejects_invalid_targets(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """非法员工/部门 ID 返回 400；未知群返回 404。"""
    await _seed(db_session)

    resp = await auth_client.post(
        "/rooms/bindings/save",
        json={"roomid": "r1", "staff_ids": [999999], "department_ids": []},
    )
    assert resp.status_code == 400

    resp = await auth_client.post(
        "/rooms/bindings/save",
        json={"roomid": "r1", "staff_ids": [], "department_ids": [999999]},
    )
    assert resp.status_code == 400

    resp = await auth_client.post(
        "/rooms/bindings/save",
        json={"roomid": "r_unknown", "staff_ids": [], "department_ids": []},
    )
    assert resp.status_code == 404
