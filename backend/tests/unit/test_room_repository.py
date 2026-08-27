#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_room_repository.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: RoomRepository.ensure_registered upsert 单测（群日摘要自动注册用）

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.room import RoomRepository


async def test_ensure_registered_inserts_then_refreshes_name(
    db_session: AsyncSession,
) -> None:
    """不存在则新增；已存在则刷新 room_name；不产生重复行。"""
    repo = RoomRepository(db_session)

    await repo.ensure_registered("room-z", "原始名")
    await db_session.flush()
    room = await repo.get_by_roomid("room-z")
    assert room is not None
    assert room.room_name == "原始名"
    first_id = room.id

    # 再次注册 → 刷新群名（on_conflict_do_update）
    await repo.ensure_registered("room-z", "新名")
    await db_session.flush()
    # 核心层 UPDATE 不会刷新 ORM 身份映射缓存，需失效后重读
    await db_session.run_sync(lambda s: s.expire_all())
    room2 = await repo.get_by_roomid("room-z")
    assert room2 is not None
    assert room2.room_name == "新名"
    assert room2.id == first_id  # 同一行，未重复新增


async def test_ensure_registered_none_name_inserts_once(
    db_session: AsyncSession,
) -> None:
    """room_name 为 None 时仍能注册，且不重复。"""
    repo = RoomRepository(db_session)
    await repo.ensure_registered("room-n", None)
    await db_session.flush()
    await repo.ensure_registered("room-n", None)
    await db_session.flush()
    room = await repo.get_by_roomid("room-n")
    assert room is not None


async def test_list_paginated_named_rooms_first(db_session: AsyncSession) -> None:
    """有群名的排在前面（NULL/空白排后），其次按群名升序。"""
    from app.models.room import Room

    db_session.add_all(
        [
            Room(roomid="r-noname"),
            Room(roomid="r-blank", room_name="   "),
            Room(roomid="r-b", room_name="B群"),
            Room(roomid="r-a", room_name="A群"),
        ]
    )
    await db_session.flush()

    repo = RoomRepository(db_session)
    items, total = await repo.list_paginated(1, 20)
    assert total == 4
    # 有名的按名称升序在前；空白串次之（非 NULL）；NULL 最后
    assert [r.roomid for r in items if r.roomid.startswith("r-")] == [
        "r-a",
        "r-b",
        "r-blank",
        "r-noname",
    ]


async def test_sync_from_chat_records_inserts_distinct_rooms(
    db_session: AsyncSession,
) -> None:
    """按 roomid 去重新增群；群名取 max；逻辑删除记录不同步；is_active/is_deleted 显式写入；幂等。"""
    from datetime import date

    from app.models.chat_record import ChatRecordDay

    db_session.add_all(
        [
            ChatRecordDay(collect_date=date(2026, 8, 1), roomid="room-a", room_name="A1"),
            ChatRecordDay(collect_date=date(2026, 8, 2), roomid="room-a", room_name="A2"),
            ChatRecordDay(collect_date=date(2026, 8, 1), roomid="room-b", room_name="B1"),
            # 逻辑删除：不应被同步
            ChatRecordDay(
                collect_date=date(2026, 8, 1),
                roomid="room-c",
                room_name="C1",
                is_deleted=1,
            ),
        ]
    )
    await db_session.flush()

    repo = RoomRepository(db_session)
    inserted = await repo.sync_from_chat_records()
    assert inserted == 2  # 仅 room-a、room-b

    # 群名取 max(room_name)："A2" > "A1"
    room_a = await repo.get_by_roomid("room-a")
    assert room_a is not None
    assert room_a.room_name == "A2"
    # from_select 显式写入 is_active/is_deleted（不依赖 server_default）
    assert room_a.is_active is True
    assert room_a.is_deleted == 0

    # 幂等：再次同步不再插入
    assert await repo.sync_from_chat_records() == 0
