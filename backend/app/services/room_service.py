#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room_service.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据业务逻辑（列表/绑定负责人/从聊天记录同步）

import base64
import binascii
from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Any, Dict, List, Optional, Set, Tuple
from zipfile import BadZipFile

from fastapi import status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.room import Room
from app.models.room_binding import RoomBinding
from app.repositories.binding_group import BindingGroupRepository, ResponderResolution
from app.repositories.department import DepartmentRepository
from app.repositories.room import RoomRepository
from app.repositories.room_binding import RoomBindingRepository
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
    绑定/更新/清除群负责人（旧单人入口，语义等价统一绑定的单人/清空）。

    绑定关系写 room_bindings（统一模型单源）：非空 → 该群绑定集合替换为该单人；
    None → 清空该群全部绑定。Room.owner_* 仅作展示快照同步维护。

    :param db: 数据库会话
    :type db: AsyncSession
    :param req: roomid + owner_staff_id（None 清除）
    :type req: RoomBindOwnerRequest
    :return: 更新后的群
    :rtype: Room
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
    # 统一绑定单源：owner 入口 = 该群绑定集合整体替换为单人（None = 清空）
    binding_repo = RoomBindingRepository(db)
    await binding_repo.replace_room_bindings(req.roomid, [req.owner_staff_id] if req.owner_staff_id is not None else [])
    await db.commit()
    return room


async def save_room_bindings(
    db: AsyncSession,
    roomid: str,
    staff_ids: List[int],
    department_ids: List[int],
) -> Room:
    """
    保存群绑定（按群全量替换绑定集合，员工/部门混合）。

    绑定恰好为单人（1 员工 + 0 部门）时回填 Room.owner 展示快照，否则清空快照。

    :param db: 数据库会话
    :type db: AsyncSession
    :param roomid: 企微群 ID
    :type roomid: str
    :param staff_ids: 员工 ID 列表
    :type staff_ids: List[int]
    :param department_ids: 部门 ID 列表
    :type department_ids: List[int]
    :return: 更新后的群
    :rtype: Room
    :raises AppException: 群不存在 / 员工或部门不存在
    """
    room_repo = RoomRepository(db)
    room = await room_repo.get_by_roomid(roomid)
    if room is None:
        raise _room_not_found()

    staff_repo = StaffRepository(db)
    for staff_id in staff_ids:
        if await staff_repo.get_by_id(staff_id) is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message=f"员工不存在: {staff_id}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    dept_repo = DepartmentRepository(db)
    for department_id in department_ids:
        if await dept_repo.get_by_id(department_id) is None:
            raise AppException(
                code=ErrorCode.INVALID_REQUEST,
                message=f"部门不存在: {department_id}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    await RoomBindingRepository(db).replace_room_bindings(roomid, staff_ids, department_ids)

    # owner 展示快照：单人绑定回填，多人/部门清空
    if len(staff_ids) == 1 and not department_ids:
        staff = await staff_repo.get_by_id(staff_ids[0])
        await room_repo.set_owner(roomid, staff.id, staff.wx_user_id, staff.name)
    else:
        await room_repo.set_owner(roomid, None, None, None)
    await db.commit()
    return await room_repo.get_by_roomid(roomid)  # type: ignore[return-value]


async def get_room_bindings(db: AsyncSession, roomid: str) -> Dict[str, Any]:
    """
    查询群绑定明细（含部门绑定的在职成员预览）。

    :param db: 数据库会话
    :type db: AsyncSession
    :param roomid: 企微群 ID
    :type roomid: str
    :return: {roomid, items: [{target_type, target_id, target_name, members}]}
    :rtype: Dict[str, Any]
    """
    binding_rows = await RoomBindingRepository(db).list_room_bindings(roomid)
    staff_ids = [b.target_id for b in binding_rows if b.target_type == RoomBinding.TARGET_STAFF]
    dept_ids = [b.target_id for b in binding_rows if b.target_type == RoomBinding.TARGET_DEPARTMENT]

    staff_names: Dict[int, str] = {}
    for staff_id in staff_ids:
        staff = await StaffRepository(db).get_by_id(staff_id)
        if staff is not None:
            staff_names[staff_id] = staff.name
    dept_names = await DepartmentRepository(db).map_names_by_ids(dept_ids) if dept_ids else {}
    dept_members: Dict[int, List[Dict[str, Any]]] = {}
    for staff in await StaffRepository(db).list_active_by_department_ids(dept_ids):
        dept_members.setdefault(staff.department_id, []).append(
            {"staff_id": staff.id, "staff_name": staff.name, "wx_user_id": staff.wx_user_id}
        )

    items: List[Dict[str, Any]] = []
    for b in binding_rows:
        if b.target_type == RoomBinding.TARGET_STAFF:
            items.append(
                {
                    "target_type": b.target_type,
                    "target_id": b.target_id,
                    "target_name": staff_names.get(b.target_id, str(b.target_id)),
                    "members": [],
                }
            )
        else:
            items.append(
                {
                    "target_type": b.target_type,
                    "target_id": b.target_id,
                    "target_name": dept_names.get(b.target_id, str(b.target_id)),
                    "members": dept_members.get(b.target_id, []),
                }
            )
    return {"roomid": roomid, "items": items}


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

    按 ``settings.BINDING_SOURCE`` 分派：
    - unified（默认）：``RoomBindingRepository.resolve_responders``，统一绑定并集
      （员工绑定 + 部门实时展开），无时段维度；
    - legacy：``BindingGroupRepository.resolve_responders``，绑定组三表并集（回滚对账用）。

    room_name 仅保留兼容，不再使用。

    :param roomid_name_pairs: 报告涉及的 (roomid, room_name) 列表
    :type roomid_name_pairs: List[Tuple[str, Optional[str]]]
    :param time_slot: 报告时段 day / evening / night（仅 legacy 源生效）
    :type time_slot: str
    :return: roomid → 解析结果（仅含非空回复人集合的群）
    :rtype: Dict[str, ResponderResolution]
    """
    roomids = [pair[0] for pair in roomid_name_pairs]
    if settings.BINDING_SOURCE == "legacy":
        return await BindingGroupRepository(db).resolve_responders(roomids, time_slot)
    return await RoomBindingRepository(db).resolve_responders(roomids)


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
    解析导入 xlsx 批量更新群名与负责人：
    A 列=群ID，B 列=群名（非空且不同则更新），E 列=负责人企微ID（留空=清除该群绑定）。

    与页面单群绑定同一口径：同步写 rooms 快照与统一绑定（room_bindings）。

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
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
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
    # 按 roomid 归并最终操作 (后写覆盖前写); rooms 快照直接改内存对象 (已由 list_all 加载并受 session 跟踪),
    # 省去逐行 set_owner 的查+flush 两轮往返; 统一绑定维护收尾批量执行。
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
    # 批量维护统一绑定（room_bindings 单源）：绑定/清除与页面单人入口同语义
    binding_repo = RoomBindingRepository(db)
    await binding_repo.bulk_replace_owner_bindings(
        binds=list(bind_map.items()),
        clears=list(clear_roomids),
    )
    await db.commit()
    return result
