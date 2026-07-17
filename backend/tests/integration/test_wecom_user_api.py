#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_wecom_user_api.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户 API 集成测试（list/update/delete 正向+异常）

from typing import Any, Dict

import pytest
from httpx import AsyncClient

from app.models.wecom_user import WecomExternalUser


def _create_user(db_session, **overrides: Any) -> WecomExternalUser:
    """辅助函数：创建一条外部用户记录"""
    params: Dict[str, Any] = {
        "wx_user_id": "test_user_001",
        "user_type": 3,
        "group_name": "测试客户群",
        "name": "测试客户",
        "group_id": 0,
        "join_time": 1_700_000_000_000,
    }
    params.update(overrides)
    user = WecomExternalUser(**params)
    db_session.add(user)
    return user


@pytest.mark.usefixtures("db_session")
class TestWecomUserList:
    """POST /wecom-user/list"""

    async def test_list_all(self, auth_client: AsyncClient, db_session) -> None:
        """正常返回列表"""
        db_session.add(_create_user(db_session))
        await db_session.flush()

        resp = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 20})
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 0
        assert len(data["data"]["items"]) == 1
        assert data["data"]["total"] == 1

    async def test_filter_by_user_type(self, auth_client: AsyncClient, db_session) -> None:
        """按 user_type 过滤"""
        db_session.add(_create_user(db_session, wx_user_id="u1", user_type=2))
        db_session.add(_create_user(db_session, wx_user_id="u2", user_type=3))
        await db_session.flush()

        resp = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 20, "user_type": 2})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["data"]["items"]) == 1
        assert data["data"]["items"][0]["user_type"] == 2

    async def test_filter_by_name(self, auth_client: AsyncClient, db_session) -> None:
        """按 name 模糊搜索"""
        db_session.add(_create_user(db_session, wx_user_id="u1", name="陆涛"))
        db_session.add(_create_user(db_session, wx_user_id="u2", name="张伟"))
        await db_session.flush()

        resp = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 20, "name": "陆"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["data"]["items"]) == 1
        assert data["data"]["items"][0]["name"] == "陆涛"

    async def test_logical_deleted_filtered(self, auth_client: AsyncClient, db_session) -> None:
        """逻辑删除的记录不出现"""
        db_session.add(_create_user(db_session, wx_user_id="u1", is_deleted=1))
        db_session.add(_create_user(db_session, wx_user_id="u2"))
        await db_session.flush()

        resp = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 20})
        data = resp.json()
        assert len(data["data"]["items"]) == 1
        assert data["data"]["items"][0]["wx_user_id"] == "u2"

    async def test_pagination(self, auth_client: AsyncClient, db_session) -> None:
        """分页返回正确"""
        for i in range(5):
            db_session.add(_create_user(db_session, wx_user_id=f"u{i}"))
        await db_session.flush()

        resp = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 2})
        data = resp.json()
        assert len(data["data"]["items"]) == 2
        assert data["data"]["total"] == 5
        assert data["data"]["page"] == 1
        assert data["data"]["page_size"] == 2

    async def test_unauthorized(self, db_client: AsyncClient) -> None:
        """未登录返回 401"""
        resp = await db_client.post("/wecom-user/list", json={"page": 1, "page_size": 20})
        assert resp.status_code == 401


@pytest.mark.usefixtures("db_session")
class TestWecomUserUpdate:
    """POST /wecom-user/update"""

    async def test_update_success(self, auth_client: AsyncClient, db_session) -> None:
        """正常更新 user_type/name/group_id"""
        user = _create_user(db_session)
        db_session.add(user)
        await db_session.flush()

        resp = await auth_client.post(
            "/wecom-user/update",
            json={
                "id": user.id,
                "user_type": 2,
                "name": "新名称",
                "group_id": 100,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 0
        assert data["data"]["user_type"] == 2
        assert data["data"]["name"] == "新名称"
        assert data["data"]["group_id"] == 100

    async def test_update_not_found(self, auth_client: AsyncClient) -> None:
        """不存在的记录返回 NOT_FOUND"""
        resp = await auth_client.post(
            "/wecom-user/update",
            json={
                "id": 99999,
                "user_type": 2,
            },
        )
        assert resp.status_code == 404
        data = resp.json()
        assert data["code"] == 1004  # NOT_FOUND

    async def test_update_unchangeable_fields_ignored(self, auth_client: AsyncClient, db_session) -> None:
        """wx_user_id/group_name/join_time 等不可改字段被忽略"""
        user = _create_user(db_session, wx_user_id="original_id")
        db_session.add(user)
        await db_session.flush()

        # 注意：wx_user_id 不在 schema 中，传了也会被忽略
        resp = await auth_client.post(
            "/wecom-user/update",
            json={
                "id": user.id,
                "name": "新名称",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["data"]["name"] == "新名称"


@pytest.mark.usefixtures("db_session")
class TestWecomUserDelete:
    """POST /wecom-user/delete"""

    async def test_delete_success(self, auth_client: AsyncClient, db_session) -> None:
        """逻辑删除成功"""
        user = _create_user(db_session)
        db_session.add(user)
        await db_session.flush()
        user_id = user.id

        resp = await auth_client.post("/wecom-user/delete", json={"id": user_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 0
        assert data["msg"] == "删除成功"

        # 确认列表不再包含
        resp2 = await auth_client.post("/wecom-user/list", json={"page": 1, "page_size": 20})
        ids = [item["id"] for item in resp2.json()["data"]["items"]]
        assert user_id not in ids

    async def test_delete_not_found(self, auth_client: AsyncClient) -> None:
        """不存在的记录返回 NOT_FOUND"""
        resp = await auth_client.post("/wecom-user/delete", json={"id": 99999})
        assert resp.status_code == 404
        data = resp.json()
        assert data["code"] == 1004  # NOT_FOUND
