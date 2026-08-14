#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: room.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 群主数据 Repository — 列表、负责人绑定、从聊天记录同步、roomid→owner 映射

from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.models.room import Room
from app.repositories.base import BaseRepository


class RoomRepository(BaseRepository[Room]):
    """群主数据访问层。"""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(model=Room, db=db)

    async def get_by_roomid(self, roomid: str) -> Optional[Room]:
        """按 roomid 查询（含逻辑删除，便于唯一性判断）。"""
        result = await self.db.execute(select(Room).where(Room.roomid == roomid))
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        keyword: Optional[str] = None,
        has_owner: Optional[bool] = None,
    ) -> Tuple[List[Room], int]:
        """
        分页查询有效群。
        :param has_owner: True 仅有负责人 / False 仅无负责人 / None 不过滤
        """
        conditions = [Room.is_deleted == 0]
        if keyword:
            kw = f"%{keyword}%"
            conditions.append(or_(Room.roomid.ilike(kw), Room.room_name.ilike(kw)))
        if has_owner is True:
            conditions.append(Room.owner_staff_id.is_not(None))
        elif has_owner is False:
            conditions.append(Room.owner_staff_id.is_(None))
        total = (await self.db.execute(select(func.count()).select_from(Room).where(*conditions))).scalar() or 0
        # 有群名（非 NULL/非空白）的排在前面，其次按群名升序，无群名的按 ID 兜底
        has_name = func.btrim(func.coalesce(Room.room_name, "")) != ""
        result = await self.db.execute(
            select(Room)
            .where(*conditions)
            .order_by(has_name.desc(), Room.room_name.asc().nulls_last(), Room.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), total

    async def list_all(self) -> List[Room]:
        """
        查询全部有效群（有群名的在前，其次按群名升序；供导出/批量绑定/全量选项使用）。

        :return: 全部有效群列表
        :rtype: List[Room]
        """
        has_name = func.btrim(func.coalesce(Room.room_name, "")) != ""
        result = await self.db.execute(
            select(Room)
            .where(Room.is_deleted == 0)
            .order_by(has_name.desc(), Room.room_name.asc().nulls_last(), Room.id.asc())
        )
        return list(result.scalars().all())

    async def set_owner(
        self,
        roomid: str,
        owner_staff_id: Optional[int],
        owner_wx_user_id: Optional[str],
        owner_name: Optional[str],
    ) -> Optional[Room]:
        """设置/更新群负责人（快照三字段一起写）。None 表示清除负责人。"""
        room = await self.get_by_roomid(roomid)
        if room is None:
            return None
        room.owner_staff_id = owner_staff_id
        room.owner_wx_user_id = owner_wx_user_id
        room.owner_name = owner_name
        await self.db.flush()
        return room

    async def sync_from_chat_records(self) -> int:
        """
        从 chat_record_days 同步群列表（roomid + room_name），已存在则跳过。
        返回新插入条数。
        """
        # from_select 不触发 Python default, 仅认 server_default; 为兼容 create_all 测试 schema(无 server_default)
        # 及保证语义明确, is_active/is_deleted 用 literal 显式给值; id/created_at/updated_at 仍由 DB 序列/server_default 填充
        stmt = (
            pg_insert(Room)
            .from_select(
                ["roomid", "room_name", "is_active", "is_deleted"],
                select(
                    ChatRecordDay.roomid,
                    func.max(ChatRecordDay.room_name),
                    literal(True),
                    literal(0),
                )
                .where(ChatRecordDay.is_deleted == 0)
                .group_by(ChatRecordDay.roomid),
            )
            .on_conflict_do_nothing(index_elements=["roomid"])
            .returning(Room.id)
        )
        result = await self.db.execute(stmt)
        return len(result.all())

    async def ensure_registered(self, roomid: str, room_name: Optional[str]) -> None:
        """
        单条 upsert 群主数据：roomid 不存在则新增，已存在则刷新 room_name。

        :param roomid: 企微群聊 ID
        :type roomid: str
        :param room_name: 群名（可为 None）
        :type room_name: Optional[str]
        :return: None
        :rtype: None
        """
        if room_name:
            stmt = (
                pg_insert(Room)
                .values(roomid=roomid, room_name=room_name)
                .on_conflict_do_update(index_elements=["roomid"], set_={"room_name": room_name})
            )
        else:
            stmt = pg_insert(Room).values(roomid=roomid).on_conflict_do_nothing(index_elements=["roomid"])
        await self.db.execute(stmt)

    async def map_roomid_to_owner_userid(self, roomids: List[str]) -> Dict[str, str]:
        """
        批量查询 roomid → 负责人 wx_user_id（供报告配对过滤用，仅活跃且已绑定）。
        """
        if not roomids:
            return {}
        result = await self.db.execute(
            select(Room.roomid, Room.owner_wx_user_id).where(
                Room.roomid.in_(roomids),
                Room.is_deleted == 0,
                Room.is_active.is_(True),
                Room.owner_wx_user_id.is_not(None),
            )
        )
        return {row[0]: row[1] for row in result.all() if row[1]}

    async def map_roomid_to_room_name(self, roomids: List[str]) -> Dict[str, str]:
        """批量查询 roomid → 群名映射（未找到的不出现在结果中）。"""
        if not roomids:
            return {}
        result = await self.db.execute(
            select(Room.roomid, Room.room_name).where(Room.roomid.in_(roomids), Room.is_deleted == 0)
        )
        return {row[0]: row[1] for row in result.all() if row[1]}
