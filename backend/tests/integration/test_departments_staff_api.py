#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_departments_staff_api.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 部门/员工管理端点集成测试

from httpx import AsyncClient

from app.core.constants import ErrorCode


class TestDepartmentsApi:
    """/departments/* — 部门管理"""

    async def test_create_and_list(self, auth_client: AsyncClient) -> None:
        """验证创建部门后可在列表查到"""
        resp = await auth_client.post(
            "/departments/create",
            json={"name": "交付组", "code": "DELIVERY", "sort_order": 1},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        dept_id = body["data"]["id"]
        assert body["data"]["name"] == "交付组"

        lst = await auth_client.post("/departments/list", json={"page": 1, "page_size": 20})
        assert lst.status_code == 200
        lbody = lst.json()
        assert lbody["code"] == 0
        assert any(item["id"] == dept_id for item in lbody["data"]["items"])

    async def test_create_duplicate_name(self, auth_client: AsyncClient) -> None:
        """验证重名创建返回 400"""
        await auth_client.post("/departments/create", json={"name": "售后组"})
        resp = await auth_client.post("/departments/create", json={"name": "售后组"})
        assert resp.status_code == 400
        assert resp.json()["code"] == ErrorCode.INVALID_REQUEST

    async def test_update(self, auth_client: AsyncClient) -> None:
        """验证更新部门名称"""
        created = await auth_client.post("/departments/create", json={"name": "原部门"})
        dept_id = created.json()["data"]["id"]
        resp = await auth_client.post("/departments/update", json={"id": dept_id, "name": "新部门"})
        assert resp.status_code == 200
        assert resp.json()["data"]["name"] == "新部门"

    async def test_update_duplicate_name(self, auth_client: AsyncClient) -> None:
        """验证更新为已存在名称返回 400"""
        await auth_client.post("/departments/create", json={"name": "独占部门"})
        other = await auth_client.post("/departments/create", json={"name": "其他部门"})
        other_id = other.json()["data"]["id"]
        resp = await auth_client.post("/departments/update", json={"id": other_id, "name": "独占部门"})
        assert resp.status_code == 400

    async def test_delete_blocked_by_staff(self, auth_client: AsyncClient) -> None:
        """验证部门下有员工时拒绝删除"""
        dept = await auth_client.post("/departments/create", json={"name": "带员工的部门"})
        dept_id = dept.json()["data"]["id"]
        await auth_client.post(
            "/staff/create",
            json={"wx_user_id": "u1", "name": "张三", "department_id": dept_id},
        )
        resp = await auth_client.post("/departments/delete", json={"id": dept_id})
        assert resp.status_code == 400

    async def test_delete_success(self, auth_client: AsyncClient) -> None:
        """验证空部门可删除"""
        dept = await auth_client.post("/departments/create", json={"name": "空部门"})
        dept_id = dept.json()["data"]["id"]
        resp = await auth_client.post("/departments/delete", json={"id": dept_id})
        assert resp.status_code == 200

    async def test_unauthorized(self, db_client: AsyncClient) -> None:
        """验证未认证访问返回 401"""
        resp = await db_client.post("/departments/list", json={"page": 1, "page_size": 10})
        assert resp.status_code == 401


class TestStaffApi:
    """/staff/* — 员工管理"""

    async def test_create_and_list(self, auth_client: AsyncClient) -> None:
        """验证创建员工后可在列表查到，含部门名"""
        dept = await auth_client.post("/departments/create", json={"name": "运营组"})
        dept_id = dept.json()["data"]["id"]
        resp = await auth_client.post(
            "/staff/create",
            json={"wx_user_id": "wx_001", "name": "李四", "department_id": dept_id},
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["wx_user_id"] == "wx_001"

        lst = await auth_client.post("/staff/list", json={"page": 1, "page_size": 20})
        assert lst.status_code == 200
        items = lst.json()["data"]["items"]
        target = [i for i in items if i["wx_user_id"] == "wx_001"]
        assert target and target[0]["department_name"] == "运营组"

    async def test_create_duplicate_wx_user_id(self, auth_client: AsyncClient) -> None:
        """验证重复 wx_user_id 返回 400"""
        await auth_client.post("/staff/create", json={"wx_user_id": "wx_dup", "name": "A"})
        resp = await auth_client.post("/staff/create", json={"wx_user_id": "wx_dup", "name": "B"})
        assert resp.status_code == 400

    async def test_create_invalid_department(self, auth_client: AsyncClient) -> None:
        """验证部门不存在返回 400"""
        resp = await auth_client.post(
            "/staff/create",
            json={"wx_user_id": "wx_x", "name": "X", "department_id": 99999},
        )
        assert resp.status_code == 400

    async def test_update_and_delete(self, auth_client: AsyncClient) -> None:
        """验证更新与删除员工"""
        created = await auth_client.post("/staff/create", json={"wx_user_id": "wx_u", "name": "U"})
        sid = created.json()["data"]["id"]
        upd = await auth_client.post("/staff/update", json={"id": sid, "name": "U2"})
        assert upd.status_code == 200
        assert upd.json()["data"]["name"] == "U2"
        dele = await auth_client.post("/staff/delete", json={"id": sid})
        assert dele.status_code == 200
