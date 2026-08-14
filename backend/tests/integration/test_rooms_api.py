#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_rooms_api.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 群绑定端点集成测试（导出 Excel / 导入批量绑定）

import base64
from io import BytesIO

from httpx import AsyncClient
from openpyxl import Workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.staff import Staff


async def test_rooms_export_and_import(auth_client: AsyncClient, db_session: AsyncSession) -> None:
    """
    导出返回 xlsx；导入按企微ID 批量绑定并落库。
    :param auth_client: 已认证客户端
    :type auth_client: AsyncClient
    :param db_session: 测试数据库会话
    :type db_session: AsyncSession
    :return: None
    :rtype: None
    """
    staff = Staff(wx_user_id="wx_x", name="王五")
    db_session.add(staff)
    await db_session.flush()
    db_session.add(Room(roomid="rx", room_name="X群"))
    await db_session.commit()

    # 导出
    resp = await auth_client.post("/rooms/export", json={})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["filename"].endswith(".xlsx")
    assert base64.b64decode(data["content_base64"])[:2] == b"PK"  # xlsx(zip) 魔数

    # 导入：rx 改名 + 绑 wx_x
    wb = Workbook()
    ws = wb.active
    ws.append(["群ID", "群名", "负责人员工ID", "负责人姓名", "负责人企微ID"])
    ws.append(["rx", "X群-改", "", "", "wx_x"])
    buf = BytesIO()
    wb.save(buf)
    resp2 = await auth_client.post(
        "/rooms/import", json={"content_base64": base64.b64encode(buf.getvalue()).decode("ascii")}
    )
    assert resp2.status_code == 200, resp2.text
    result = resp2.json()["data"]
    assert result["total_rows"] == 1
    assert result["renamed"] == 1
    assert result["bound"] == 1
    assert result["cleared"] == 0

    # 列表可见改名与绑定结果
    resp3 = await auth_client.post("/rooms/list", json={"page": 1, "page_size": 20, "keyword": "rx"})
    assert resp3.status_code == 200
    items = resp3.json()["data"]["items"]
    assert items and items[0]["owner_staff_id"] == staff.id
    assert items[0]["owner_wx_user_id"] == "wx_x"
    assert items[0]["room_name"] == "X群-改"
