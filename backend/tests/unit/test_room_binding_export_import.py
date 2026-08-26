#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_room_binding_export_import.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 群绑定 Excel 导出/批量导入单测（含隐式绑定组口径一致性）

import base64
from io import BytesIO

from openpyxl import Workbook, load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.staff import Staff
from app.repositories.binding_group import BindingGroupRepository
from app.repositories.room import RoomRepository
from app.services import room_service


async def test_export_and_import_roundtrip(db_session: AsyncSession) -> None:
    """导出含全部群与负责人；导入按 E 列企微ID 批量绑定/清除，未知项入统计。"""
    s1 = Staff(wx_user_id="wx_a", name="张三")
    s2 = Staff(wx_user_id="wx_b", name="李四")
    db_session.add_all([s1, s2])
    await db_session.flush()
    db_session.add_all(
        [
            Room(
                roomid="r1",
                room_name="群一",
                owner_staff_id=s1.id,
                owner_wx_user_id="wx_a",
                owner_name="张三",
            ),
            Room(roomid="r2", room_name="群二"),
            Room(roomid="r3"),
        ]
    )
    await db_session.flush()

    # 导出
    filename, content_base64 = await room_service.export_rooms(db_session)
    assert filename.endswith(".xlsx")
    wb = load_workbook(BytesIO(base64.b64decode(content_base64)))
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0] == ("群ID", "群名", "负责人员工ID", "负责人姓名", "负责人企微ID")
    assert len(rows) == 4  # 表头 + 3 个群

    # 构造导入：r2 改名+绑 wx_b；r1 清空（群名不变不计改名）；r4 未知群；r3 绑未知员工
    wb2 = Workbook()
    ws = wb2.active
    ws.append(["群ID", "群名", "负责人员工ID", "负责人姓名", "负责人企微ID"])
    ws.append(["r2", "群二-新名", "", "", "wx_b"])
    ws.append(["r1", "群一", "", "", ""])
    ws.append(["r4", "", "", "", "wx_a"])
    ws.append(["r3", "", "", "", "wx_ghost"])
    buf = BytesIO()
    wb2.save(buf)

    result = await room_service.import_room_bindings(db_session, base64.b64encode(buf.getvalue()).decode("ascii"))

    assert result["total_rows"] == 4
    assert result["renamed"] == 1
    assert result["bound"] == 1
    assert result["cleared"] == 1
    assert result["unknown_roomids"] == ["r4"]
    assert result["unknown_staff_ids"] == ["wx_ghost"]

    # 落库校验：群名与 rooms 快照
    room_repo = RoomRepository(db_session)
    r1 = await room_repo.get_by_roomid("r1")
    r2 = await room_repo.get_by_roomid("r2")
    assert r1.owner_staff_id is None and r1.owner_wx_user_id is None
    assert r2.room_name == "群二-新名"
    assert r2.owner_staff_id == s2.id and r2.owner_wx_user_id == "wx_b"

    # 隐式绑定组口径一致：r1 清除后不再命中，r2 独占命中 wx_b
    res = await BindingGroupRepository(db_session).resolve_responders(["r1", "r2"], "day")
    assert "r1" not in res
    assert res["r2"].mode == "exclusive"
    assert res["r2"].responder_wx_user_ids == {"wx_b"}


async def test_import_skips_blank_rows(db_session: AsyncSession) -> None:
    """群ID 为空的行跳过，不计入 total_rows。"""
    db_session.add(Room(roomid="r9", room_name="群九"))
    await db_session.flush()
    wb = Workbook()
    ws = wb.active
    ws.append(["群ID", "群名", "负责人员工ID", "负责人姓名", "负责人企微ID"])
    ws.append(["", "", "", "", ""])
    ws.append([None, "x", "", "", "wx_a"])
    buf = BytesIO()
    wb.save(buf)

    result = await room_service.import_room_bindings(db_session, base64.b64encode(buf.getvalue()).decode("ascii"))
    assert result["total_rows"] == 0
    assert result["bound"] == 0
    assert result["cleared"] == 0


async def test_import_rejects_invalid_file(db_session: AsyncSession) -> None:
    """非法 base64 / 非 xlsx 内容抛 AppException(400)，而非 500。"""
    import pytest

    from app.core.exceptions import AppException

    with pytest.raises(AppException) as exc_info:
        await room_service.import_room_bindings(db_session, "!!!not-base64!!!")
    assert exc_info.value.status_code == 400

    with pytest.raises(AppException) as exc_info:
        await room_service.import_room_bindings(db_session, base64.b64encode(b"not a zip").decode("ascii"))
    assert exc_info.value.status_code == 400
