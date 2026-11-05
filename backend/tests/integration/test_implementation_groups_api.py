#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_implementation_groups_api.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 实施组管理端点集成测试（CRUD 正反向；spec: implementation-group「实施组模型与管理接口」）

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.staff import Staff


async def _seed(db_session: AsyncSession) -> tuple:
    """预置两个部门与三名员工（跨部门编组用）。"""
    d1 = Department(name="销售部")
    d2 = Department(name="研发部")
    db_session.add_all([d1, d2])
    await db_session.flush()
    s1 = Staff(wx_user_id="wx_s1", name="销售甲", department_id=d1.id)
    s2 = Staff(wx_user_id="wx_s2", name="研发乙", department_id=d2.id)
    s3 = Staff(wx_user_id="wx_s3", name="员工丙")
    db_session.add_all([s1, s2, s3])
    await db_session.commit()
    return s1, s2, s3


async def test_create_list_update_delete_flow(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    创建（跨部门成员）→ 列表（成员明细）→ 更新（成员全量替换）→ 删除（列表不可见）。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    s1, s2, s3 = await _seed(db_session)

    resp = await auth_client.post(
        "/implementation-groups/create",
        json={"name": "实施一组", "staff_ids": [s1.id, s2.id]},
    )
    assert resp.status_code == 200, resp.text
    group = resp.json()["data"]
    assert group["name"] == "实施一组"
    assert sorted(m["wx_user_id"] for m in group["members"]) == ["wx_s1", "wx_s2"]
    group_id = group["id"]

    resp = await auth_client.post(
        "/implementation-groups/list",
        json={"page": 1, "page_size": 10},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["members"][0]["staff_name"] is not None

    # 成员全量替换：s2 → s3
    resp = await auth_client.post(
        "/implementation-groups/update",
        json={"id": group_id, "staff_ids": [s1.id, s3.id]},
    )
    assert resp.status_code == 200, resp.text
    assert sorted(m["wx_user_id"] for m in resp.json()["data"]["members"]) == ["wx_s1", "wx_s3"]

    resp = await auth_client.post("/implementation-groups/delete", json={"id": group_id})
    assert resp.status_code == 200, resp.text
    resp = await auth_client.post("/implementation-groups/list", json={"page": 1, "page_size": 10})
    assert resp.json()["data"]["total"] == 0


async def test_duplicate_name_business_error(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """重复组名：返回业务错误（code != 0）。"""
    s1, _, _ = await _seed(db_session)
    body = {"name": "重名组", "staff_ids": [s1.id]}
    resp = await auth_client.post("/implementation-groups/create", json=body)
    assert resp.status_code == 200
    resp = await auth_client.post("/implementation-groups/create", json=body)
    assert resp.json()["code"] != 0
    assert "已存在" in resp.json()["msg"]


async def test_invalid_member_business_error(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """成员含不存在员工：业务错误、不落库。"""
    await _seed(db_session)
    resp = await auth_client.post(
        "/implementation-groups/create",
        json={"name": "非法组", "staff_ids": [999999]},
    )
    assert resp.json()["code"] != 0
    resp = await auth_client.post("/implementation-groups/list", json={"page": 1, "page_size": 10})
    names = [i["name"] for i in resp.json()["data"]["items"]]
    assert "非法组" not in names


async def test_update_unknown_group_404(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """更新不存在的组：404 业务错误。"""
    await _seed(db_session)
    resp = await auth_client.post("/implementation-groups/update", json={"id": 999999, "name": "改名"})
    assert resp.status_code == 404
