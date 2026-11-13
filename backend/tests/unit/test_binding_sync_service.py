#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_sync_service.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 绑定自动维护服务单测 — 三档模式 / 提案生成与幂等 / auto 直改留痕 / 未知代号统计
#        （spec: binding-sync「绑定自动跟随」「每日检查与变更提案」「审核应用(auto 档)」）

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_change_proposal import BindingChangeProposal
from app.models.room import Room
from app.models.room_binding import RoomBinding
from app.models.staff import Staff
from app.repositories.system_config import SystemConfigRepository
from app.services.binding_sync import BindingSyncService


async def _seed(db: AsyncSession) -> None:
    """种子：两名员工 + 三个群（贝名漂移群 / 无代号群 / 未知代号群）+ 绑定。"""
    db.add(Staff(wx_user_id="tangbei", name="唐贝", is_active=True))
    db.add(Staff(wx_user_id="zhangzhigao", name="张志高", is_active=True))
    db.add(Room(roomid="R_drift", room_name="1Z（高）天津群"))
    db.add(Room(roomid="R_nocode", room_name="七条渔-广州分仓&观麦"))
    db.add(Room(roomid="R_unknown", room_name="（刘）信阳申百&观麦实施"))
    await db.flush()
    tangbei_id = (await db.execute(select(Staff.id).where(Staff.wx_user_id == "tangbei"))).scalar()
    db.add(RoomBinding(roomid="R_drift", target_type="staff", target_id=tangbei_id))
    await db.flush()


async def _set_mode(db: AsyncSession, mode: str) -> None:
    await SystemConfigRepository(db).upsert("binding_auto_sync.mode", mode)


class TestCheckRoom:
    """改名钩子：review 产提案 / auto 直改留痕 / off 与无漂移不动。"""

    async def test_review_creates_pending_proposal(self, db_session: AsyncSession) -> None:
        """review 档：交接改名 → 待审提案（现绑定唐贝 → 推断张志高）。"""
        await _seed(db_session)
        await _set_mode(db_session, "review")

        proposal = await BindingSyncService(db_session).check_room("R_drift", "Z（贝）天津群", "1Z（高）天津群")

        assert proposal is not None and proposal.status == "pending"
        assert json.loads(proposal.current_binding) == ["tangbei"]
        assert json.loads(proposal.inferred_binding) == ["zhangzhigao"]
        assert proposal.rule_desc == "code:高" and proposal.source == "rename"

    async def test_no_drift_no_proposal(self, db_session: AsyncSession) -> None:
        """推断与当前绑定一致：无提案。"""
        await _seed(db_session)
        await _set_mode(db_session, "review")

        proposal = await BindingSyncService(db_session).check_room("R_drift", "Z（贝）天津群", "Z（贝）天津群")

        assert proposal is None

    async def test_off_mode_noop(self, db_session: AsyncSession) -> None:
        """off 档：不检查不出手。"""
        await _seed(db_session)
        await _set_mode(db_session, "off")

        assert await BindingSyncService(db_session).check_room("R_drift", "旧", "1Z（高）天津群") is None

    async def test_auto_applies_and_leaves_trace(self, db_session: AsyncSession) -> None:
        """auto 档：直接替换绑定（走保存语义含 owner 快照）并落 approved(auto) 提案留痕。"""
        await _seed(db_session)
        await _set_mode(db_session, "auto")

        proposal = await BindingSyncService(db_session).check_room("R_drift", "Z（贝）天津群", "1Z（高）天津群")

        assert proposal is not None and proposal.status == "approved" and proposal.source == "auto"
        room = (await db_session.execute(select(Room).where(Room.roomid == "R_drift"))).scalars().first()
        assert room.owner_wx_user_id == "zhangzhigao"  # owner 快照派生
        bindings = (
            (
                await db_session.execute(
                    select(RoomBinding).where(RoomBinding.roomid == "R_drift", RoomBinding.is_deleted == 0)
                )
            )
            .scalars()
            .all()
        )
        assert len(bindings) == 1


class TestSyncAll:
    """全量比对：漂移提案 / 无代号跳过 / 未知代号统计 / 同群 pending 幂等。"""

    async def test_review_full_run(self, db_session: AsyncSession) -> None:
        """review 档全量：R_drift 产 1 提案, R_nocode 跳过, R_unknown 计入未知代号。"""
        await _seed(db_session)
        await _set_mode(db_session, "review")

        summary = await BindingSyncService(db_session).sync_all()

        assert summary["mode"] == "review"
        assert summary["proposals"] == 1
        assert summary["unchanged"] == 0
        assert summary["unknown"] == {"刘": 1}

    async def test_pending_idempotent_rerun(self, db_session: AsyncSession) -> None:
        """同群 pending 唯一：二次全量不新建提案。"""
        await _seed(db_session)
        await _set_mode(db_session, "review")
        service = BindingSyncService(db_session)

        await service.sync_all()
        summary2 = await service.sync_all()

        count = len(
            (await db_session.execute(select(BindingChangeProposal).where(BindingChangeProposal.roomid == "R_drift")))
            .scalars()
            .all()
        )
        assert count == 1
        assert summary2["proposals"] == 0  # 二轮无新增（幂等更新未计新）

    async def test_off_mode_empty_summary(self, db_session: AsyncSession) -> None:
        """off 档：空转零动作。"""
        await _seed(db_session)
        await _set_mode(db_session, "off")

        summary = await BindingSyncService(db_session).sync_all()

        assert summary == {"mode": "off", "proposals": 0, "auto_applied": 0, "unchanged": 0, "unknown": {}}


class TestBindingSyncCheckTask:
    """任务级回归（2026-11-13 生产事故）：runner 的 async with 只 close 不提交，
    任务体必须显式 commit，否则夜间全量比对产出的提案整夜回滚（10-30 后零产出根因）。"""

    async def test_task_commits_after_sync_all(self) -> None:
        """binding_sync_check 在 sync_all 后必须 await db.commit()。"""
        from unittest.mock import AsyncMock, patch

        from scheduler.binding_sync.sync_task import binding_sync_check
        from scheduler.runner import TaskContext

        db = AsyncMock()
        with patch("scheduler.binding_sync.sync_task.BindingSyncService") as svc_cls:
            svc_cls.return_value.sync_all = AsyncMock(
                return_value={"mode": "review", "proposals": 2, "auto_applied": 0, "unchanged": 5, "unknown": {}}
            )
            await binding_sync_check(TaskContext(db=db))

        svc_cls.return_value.sync_all.assert_awaited_once()
        db.commit.assert_awaited_once()
