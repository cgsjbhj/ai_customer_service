#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_groups_api.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 绑定组管理端点集成测试（只读过渡期：list/get 可用，save/delete 拒绝——统一群绑定取代）

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.staff import Staff
from app.repositories.binding_group import BindingGroupRepository


async def test_binding_group_read_endpoints_still_work(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    只读过渡：直接经仓储预置一个组后，list/get 正常返回（历史数据可查）。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    s1 = Staff(wx_user_id="wx_a", name="张三")
    db_session.add(s1)
    await db_session.flush()
    group = await BindingGroupRepository(db_session).save_aggregate(
        None, "历史绑定组", "day", "shared", True, [s1.id], ["r1", "r2"]
    )
    await db_session.commit()
    gid = group.id

    resp = await auth_client.post("/binding-groups/list", json={"page": 1, "page_size": 20})
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"]["items"] if i["id"] == gid)
    assert item["member_count"] == 1
    assert item["room_count"] == 2

    resp = await auth_client.post("/binding-groups/get", json={"id": gid})
    assert resp.status_code == 200
    detail = resp.json()["data"]
    assert detail["members"][0]["staff_name"] == "张三"
    assert {r["roomid"] for r in detail["rooms"]} == {"r1", "r2"}


async def test_binding_group_write_endpoints_rejected(auth_client: AsyncClient) -> None:
    """只读过渡：save/delete 返回业务错误（400, code != 0），提示已由统一群绑定取代。"""
    resp = await auth_client.post(
        "/binding-groups/save",
        json={"name": "x", "time_slot": "all", "staff_ids": [], "roomids": []},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] != 0
    assert "统一群绑定" in resp.json()["msg"]

    resp = await auth_client.post("/binding-groups/delete", json={"id": 1})
    assert resp.status_code == 400
    assert resp.json()["code"] != 0
