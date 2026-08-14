#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_service.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据业务逻辑（列表/绑定负责人/从聊天记录同步）

from typing import Any, Dict, List, Optional, Set, Tuple

import base64
import binascii
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import BadZipFile

from fastapi import status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.room import Room
from app.repositories.binding_group import BindingGroupRepository, ResponderResolution
from app.repositories.room import RoomRepository
from app.repositories.staff import StaffRepository
from app.schemas.room import RoomBindOwnerRequest

CST = timezone(timedelta(hours=8))
_HEADER_FILL = PatternFill(start_color="FF2D8CF0", end_color="FF2D8CF0", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFFFF", bold=True)
_EXPORT_HEADERS = ["群ID", "群名", "负责人员工ID", "负责人姓名", "负责人企微ID"]


def _room_not_found() -> AppException:
    return AppException(
        code=ErrorCode.NOT_FOUND,
        message="群不存在",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _invalid_import(detail: str) -> AppException:
    return AppException(
        code=ErrorCode.INVALID_REQUEST,
        message=f"导入文件无效：{detail}",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


async def list_rooms(
    db: AsyncSession,
    page: int,
    page_size: int,
    keyword: Optional[str] = None,
    has_owner: Optional[bool] = None,
) -> Tuple[List[Room], int]:
    """分页查询群。"""
    return await RoomRepository(db).list_paginated(page, page_size, keyword, has_owner)


async def bind_owner(db: AsyncSession, req: RoomBindOwnerRequest) -> Room:
    """
    绑定/更新/清除群负责人。
    :param req: roomid + owner_staff_id（None 清除）
    :raises AppException: 群不存在 / 员工不存在
    """
    repo = RoomRepository(db)
    owner_wx_user_id: Optional[str] = None
    owner_name: Optional[str] = None
    if req.owner_staff_id is not None:
        staff = await StaffRepository(db).get_by_id(req.owner_staff_id)
        if staff is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message="员工不存在",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        owner_wx_user_id = staff.wx_user_id
        owner_name = staff.name
    room = await repo.set_owner(req.roomid, req.owner_staff_id, owner_wx_user_id, owner_name)
    if room is None:
        raise _room_not_found()
    # 同步维护 owner 隐式绑定组（报告口径的权威来源；设置→upsert，清除→逻辑删除）
    await BindingGroupRepository(db).ensure_owner_binding(req.roomid, req.owner_staff_id)
    await db.commit()
    return room


async def sync_from_chat_records(db: AsyncSession) -> int:
    """从 chat_record_days 同步群列表到 rooms，返回新增条数。"""
    inserted = await RoomRepository(db).sync_from_chat_records()
    await db.commit()
    return inserted


async def map_roomid_to_owner_userid(db: AsyncSession, roomids: List[str]) -> Dict[str, str]:
    """批量查询 roomid → 负责人 wx_user_id（供报告配对过滤用）。"""
    return await RoomRepository(db).map_roomid_to_owner_userid(roomids)


async def map_roomid_to_bound_responders(
    db: AsyncSession,
    roomid_name_pairs: List[Tuple[str, Optional[str]]],
    time_slot: str,
) -> Dict[str, ResponderResolution]:
    """
    构建报告配对口径：roomid → ResponderResolution(有效回复人集合, 负责模式)。

    数据驱动：委托 ``BindingGroupRepository.resolve_responders``，命中
    ``time_slot ∈ {time_slot, 'all'}`` 的绑定组成员并集，并按并集人数派生负责模式。
    room_name 仅保留兼容，不再使用。

    :param roomid_name_pairs: 报告涉及的 (roomid, room_name) 列表
    :type roomid_name_pairs: List[Tuple[str, Optional[str]]]
    :param time_slot: 报告时段 day / evening / night
    :type time_slot: str
    :return: roomid → 解析结果（仅含非空回复人集合的群）
    :rtype: Dict[str, ResponderResolution]
    """
    roomids = [pair[0] for pair in roomid_name_pairs]
    return await BindingGroupRepository(db).resolve_responders(roomids, time_slot)


async def export_rooms(db: AsyncSession) -> Tuple[str, str]:
    """
    导出全部有效群及负责人为 xlsx（列：群ID/群名/负责人员工ID/负责人姓名/负责人企微ID）。

    :param db: 数据库会话
    :type db: AsyncSession
    :return: (文件名, xlsx 字节 base64)
    :rtype: Tuple[str, str]
    """
    rooms = await RoomRepository(db).list_all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "群绑定"
    sheet.append(_EXPORT_HEADERS)
    for cell in sheet[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r in rooms:
        sheet.append(
            [
                r.roomid,
                r.room_name or "",
                r.owner_staff_id if r.owner_staff_id is not None else "",
                r.owner_name or "",
                r.owner_wx_user_id or "",
            ]
        )
    widths = [36, 28, 16, 16, 24]
    for idx, w in enumerate(widths, 1):
        sheet.column_dimensions[sheet.cell(row=1, column=idx).column_letter].width = w
    buf = BytesIO()
    workbook.save(buf)
    filename = f"room_bindings_{datetime.now(CST).strftime('%Y%m%d')}.xlsx"
    return filename, base64.b64encode(buf.getvalue()).decode("ascii")


async def import_room_bindings(db: AsyncSession, content_base64: str) -> Dict[str, Any]:
    """
    解析导入 xlsx 批量更新群名与负责人：A 列=群ID，B 列=群名（非空且不同则更新），E 列=负责人企微ID（留空=清除该群绑定）。

    与页面单群绑定同一口径：同步写 rooms 快照与 owner 隐式绑定组。

    :param db: 数据库会话
    :type db: AsyncSession
    :param content_base64: 导入文件 xlsx 字节 base64
    :type content_base64: str
    :return: {total_rows, renamed, bound, cleared, unknown_roomids, unknown_staff_ids}
    :rtype: Dict[str, Any]
    :raises AppException: base64 非法或文件不是有效 xlsx 时返回 400（而非 500）
    """
    try:
        content = base64.b64decode(content_base64, validate=True)
    except binascii.Error as exc:
        raise _invalid_import("base64 解码失败") from exc
    workbook = None
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        rows = [row for row in sheet.iter_rows(min_row=2, values_only=True)]
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise _invalid_import("不是有效的 xlsx 文件") from exc
    finally:
        if workbook is not None:
            workbook.close()

    room_repo = RoomRepository(db)
    rooms_by_id = {r.roomid: r for r in await room_repo.list_all()}
    wx_list = list(
        dict.fromkeys(
            str(row[4]).strip() for row in rows if len(row) >= 5 and row[4] is not None and str(row[4]).strip()
        )
    )
    staff_by_wx = await StaffRepository(db).map_active_by_wx_user_ids(wx_list) if wx_list else {}

    result: Dict[str, Any] = {
        "total_rows": 0,
        "renamed": 0,
        "bound": 0,
        "cleared": 0,
        "unknown_roomids": [],
        "unknown_staff_ids": [],
    }
    binding_repo = BindingGroupRepository(db)
    # 按 roomid 归并最终操作 (后写覆盖前写); rooms 快照直接改内存对象 (已由 list_all 加载并受 session 跟踪),
    # 省去逐行 set_owner 的查+flush 两轮往返; 绑定组维护收尾一次批量执行。
    bind_map: Dict[str, int] = {}  # roomid -> staff_id
    clear_roomids: Set[str] = set()
    for row in rows:
        roomid = str(row[0]).strip() if row[0] is not None else ""
        if not roomid:
            continue  # 空行跳过
        result["total_rows"] += 1
        new_name = str(row[1]).strip() if len(row) >= 2 and row[1] is not None else ""
        wx = str(row[4]).strip() if len(row) >= 5 and row[4] is not None else ""
        if roomid not in rooms_by_id:
            result["unknown_roomids"].append(roomid)
            continue
        room = rooms_by_id[roomid]
        if new_name and (room.room_name or "") != new_name:
            room.room_name = new_name
            result["renamed"] += 1
        if not wx:
            room.owner_staff_id = None
            room.owner_wx_user_id = None
            room.owner_name = None
            clear_roomids.add(roomid)
            bind_map.pop(roomid, None)
            result["cleared"] += 1
            continue
        staff = staff_by_wx.get(wx)
        if staff is None:
            result["unknown_staff_ids"].append(wx)
            continue
        room.owner_staff_id = staff.id
        room.owner_wx_user_id = staff.wx_user_id
        room.owner_name = staff.name
        bind_map[roomid] = staff.id
        clear_roomids.discard(roomid)
        result["bound"] += 1
    # 批量维护 owner 隐式绑定组 (全量仅 3~8 次往返), 避免逐行 DB 往返把导入拖过前端 15s 超时
    await binding_repo.apply_owner_bindings_bulk(
        binds=list(bind_map.items()),
        clears=list(clear_roomids),
    )
    await db.commit()
    return result
