#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: migrate_binding_groups.py
# @Author: Wsl
# @Date: 2026/8/14
# @Desc: 一次性数据迁移 — rooms.owner 与特殊分组配置迁入绑定组；历史事件回填 is_timeout
#        部署后手动执行：python scripts/migrate_binding_groups.py

import asyncio
import sys
from pathlib import Path
from typing import List, Set, Tuple

from sqlalchemy import select, update

# 自举 backend 根目录到 sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.binding_group import (
    BindingGroup,
    BindingGroupMember,
    BindingGroupRoom,
)  # noqa: E402
from app.models.chat_analysis_report import ChatAnalysisReplyEvent  # noqa: E402
from app.models.room import Room  # noqa: E402
from app.models.staff import Staff  # noqa: E402
from app.repositories.binding_group import BindingGroupRepository  # noqa: E402

# 迁移用的历史特殊分组配置（已在 config 下线，此处固化已知历史值供一次性迁移）
LEGACY_SPECIAL_PREFIXES: List[str] = ["【央厨】", "【新架构】", "【轻巧】"]
LEGACY_SPECIAL_OWNER_IDS: List[str] = [
    "zhibanjingli",
    "linyanchan",
    "tanzhengrong",
    "TianYi",
    "zouye",
]


async def migrate_owners(db) -> int:
    """
    rooms.owner_staff_id 非空 → 隐式 owner 绑定组（exclusive, all）。

    :param db: 数据库会话
    :return: 迁移的群数
    :rtype: int
    """
    rows = (
        (await db.execute(select(Room).where(Room.owner_staff_id.is_not(None), Room.is_deleted == 0))).scalars().all()
    )
    repo = BindingGroupRepository(db)
    for room in rows:
        await repo.ensure_owner_binding(room.roomid, room.owner_staff_id)
    await db.commit()
    return len(rows)


async def migrate_special_groups(db) -> Tuple[int, Set[str]]:
    """
    特殊分组（群名前缀 + 共享负责人 userid）→ 每个前缀一个 shared 绑定组。

    :param db: 数据库会话
    :return: (创建的绑定组数, 未命中员工表的 userid 集合)
    :rtype: Tuple[int, Set[str]]
    """
    prefixes: List[str] = list(LEGACY_SPECIAL_PREFIXES)
    owner_ids: List[str] = list(LEGACY_SPECIAL_OWNER_IDS)
    if not prefixes or not owner_ids:
        return 0, set()
    staff_rows = (
        (
            await db.execute(
                select(Staff).where(
                    Staff.wx_user_id.in_(owner_ids),
                    Staff.is_deleted == 0,
                    Staff.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    staff_ids: List[int] = [s.id for s in staff_rows]
    missing: Set[str] = set(owner_ids) - {s.wx_user_id for s in staff_rows}

    rooms = (await db.execute(select(Room).where(Room.is_deleted == 0))).scalars().all()
    count = 0
    for prefix in prefixes:
        prefix_rooms = [r for r in rooms if r.room_name and r.room_name.startswith(prefix)]
        if not prefix_rooms:
            continue
        group_name = f"special:{prefix}"
        existing = (await db.execute(select(BindingGroup).where(BindingGroup.name == group_name))).scalar_one_or_none()
        if existing is not None:
            continue  # 已迁移，幂等跳过
        group = BindingGroup(name=group_name, time_slot="all", mode="shared", is_active=True)
        db.add(group)
        await db.flush()
        for sid in staff_ids:
            db.add(BindingGroupMember(binding_group_id=group.id, staff_id=sid))
        for r in prefix_rooms:
            db.add(BindingGroupRoom(binding_group_id=group.id, roomid=r.roomid))
        count += 1
    await db.commit()
    return count, missing


async def backfill_is_timeout(db) -> int:
    """
    历史事件回填 is_timeout：is_timeout 为空且已回复 → 按阈值判定。

    :param db: 数据库会话
    :return: 更新行数
    :rtype: int
    """
    # 离线回填脚本保持 env 阈值口径（无控制中心会话上下文）；线上日报判定走控制中心（spec: chat-reply-timeout-metric）
    threshold = settings.CHAT_ANALYSIS_TIMEOUT_SECONDS
    result = await db.execute(
        update(ChatAnalysisReplyEvent)
        .where(
            ChatAnalysisReplyEvent.is_timeout.is_(None),
            ChatAnalysisReplyEvent.reply_duration_seconds.is_not(None),
            ChatAnalysisReplyEvent.is_deleted == 0,
        )
        .values(is_timeout=ChatAnalysisReplyEvent.reply_duration_seconds >= threshold)
    )
    await db.commit()
    return int(result.rowcount or 0)


async def main() -> None:
    """执行迁移并打印汇总。"""
    async with AsyncSessionLocal() as db:
        owners = await migrate_owners(db)
        groups, missing = await migrate_special_groups(db)
        timeout_n = await backfill_is_timeout(db)
    print(f"owners -> implicit binding groups: {owners}")
    print(f"special -> shared binding groups: {groups}")
    if missing:
        print(f"WARN: special owner userids not in active staff: {sorted(missing)}")
    print(f"is_timeout backfilled rows: {timeout_n}")


if __name__ == "__main__":
    asyncio.run(main())
