#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_groups_api.py
# @Author: Wsl
# @Date: 2026/8/13
# @Desc: 绑定组管理端点集成测试（创建/列表/详情/更新/删除/校验）

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.staff import Staff


async def _create_staff(db_session: AsyncSession, wx: str, name: str) -> Staff:
    staff = Staff(wx_user_id=wx, name=name)
    db_session.add(staff)
    await db_session.flush()
    return staff


async def test_binding_group_crud(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    绑定组创建→列表→详情→更新→删除 全流程。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    s1 = await _create_staff(db_session, "wx_a", "张三")
    s2 = await _create_staff(db_session, "wx_b", "李四")
    await db_session.commit()

    # 1) 创建
    resp = await auth_client.post(
        "/binding-groups/save",
        json={
            "name": "央厨值班组",
            "time_slot": "day",
            "mode": "shared",
            "staff_ids": [s1.id],
            "roomids": ["r1", "r2"],
        },
    )
    assert resp.status_code == 200, resp.text
    group = resp.json()["data"]
    gid = group["id"]
    assert group["name"] == "央厨值班组"
    assert group["mode"] == "shared"

    # 2) 列表含成员数/群数
    resp = await auth_client.post("/binding-groups/list", json={"page": 1, "page_size": 20})
    assert resp.status_code == 200
    item = next(i for i in resp.json()["data"]["items"] if i["id"] == gid)
    assert item["member_count"] == 1
    assert item["room_count"] == 2

    # 3) 详情含成员与群
    resp = await auth_client.post("/binding-groups/get", json={"id": gid})
    assert resp.status_code == 200
    detail = resp.json()["data"]
    assert len(detail["members"]) == 1
    assert detail["members"][0]["staff_name"] == "张三"
    assert {r["roomid"] for r in detail["rooms"]} == {"r1", "r2"}

    # 4) 更新（改名 + 增成员）
    resp = await auth_client.post(
        "/binding-groups/save",
        json={
            "id": gid,
            "name": "央厨值班组-改",
            "time_slot": "day",
            "mode": "shared",
            "staff_ids": [s1.id, s2.id],
            "roomids": ["r1"],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["name"] == "央厨值班组-改"
    resp = await auth_client.post("/binding-groups/get", json={"id": gid})
    detail = resp.json()["data"]
    assert detail["member_count"] == 2
    assert detail["room_count"] == 1

    # 5) 删除后详情 404
    resp = await auth_client.post("/binding-groups/delete", json={"id": gid})
    assert resp.status_code == 200
    resp = await auth_client.post("/binding-groups/get", json={"id": gid})
    assert resp.status_code == 404


async def test_binding_group_save_rejects_invalid_staff(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """无效员工 ID 返回 400。"""
    resp = await auth_client.post(
        "/binding-groups/save",
        json={"name": "x", "time_slot": "all", "staff_ids": [999999], "roomids": []},
    )
    assert resp.status_code == 400


async def test_binding_group_save_dedupes_duplicate_ids(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """staff_ids/roomids 含重复值时服务端去重，不触发唯一约束 500。"""
    s1 = await _create_staff(db_session, "wx_dup", "王二")
    await db_session.commit()

    resp = await auth_client.post(
        "/binding-groups/save",
        json={
            "name": "去重组",
            "time_slot": "all",
            "mode": "auto",
            "staff_ids": [s1.id, s1.id],
            "roomids": ["rd1", "rd1"],
        },
    )
    assert resp.status_code == 200, resp.text

    resp = await auth_client.post("/binding-groups/get", json={"id": resp.json()["data"]["id"]})
    detail = resp.json()["data"]
    assert detail["member_count"] == 1
    assert detail["room_count"] == 1


async def test_binding_group_save_accepts_night_slot(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """night（凌晨 00:00-09:00）值班时段允许创建。"""
    s1 = await _create_staff(db_session, "wx_night", "赵五")
    await db_session.commit()

    resp = await auth_client.post(
        "/binding-groups/save",
        json={
            "name": "凌晨值班组",
            "time_slot": "night",
            "staff_ids": [s1.id],
            "roomids": ["rn1"],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["time_slot"] == "night"


async def test_binding_group_save_rejects_unknown_slot(
    auth_client: AsyncClient,
) -> None:
    """非法值班时段返回 400。"""
    resp = await auth_client.post(
        "/binding-groups/save",
        json={"name": "x", "time_slot": "midnight", "staff_ids": [], "roomids": []},
    )
    assert resp.status_code == 400
