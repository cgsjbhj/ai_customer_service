#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_binding_sync_api.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 绑定自动维护接口集成测试 — 提案列表/同意应用/拒绝留痕 + 规则读写 + 模式与状态
#        （spec: binding-sync「审核应用」「推断规则可配置」）

import json

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_change_proposal import BindingChangeProposal
from app.models.room import Room
from app.models.room_binding import RoomBinding
from app.models.staff import Staff


async def _seed(db: AsyncSession) -> int:
    """种子：两名员工 + 漂移群与绑定 + 一条待审提案, 返回提案 id。"""
    db.add(Staff(wx_user_id="tangbei", name="唐贝", is_active=True))
    db.add(Staff(wx_user_id="zhangzhigao", name="张志高", is_active=True))
    db.add(Room(roomid="R_api", room_name="1Z（高）API群"))
    await db.flush()
    tangbei = (await db.execute(select(Staff.id).where(Staff.wx_user_id == "tangbei"))).scalar()
    db.add(RoomBinding(roomid="R_api", target_type="staff", target_id=tangbei))
    proposal = BindingChangeProposal(
        roomid="R_api",
        old_room_name="Z（贝）API群",
        new_room_name="1Z（高）API群",
        current_binding=json.dumps(["tangbei"]),
        inferred_binding=json.dumps(["zhangzhigao"]),
        rule_desc="code:高",
        source="rename",
        status="pending",
    )
    db.add(proposal)
    await db.flush()
    return proposal.id


class TestProposalApi:
    """提案列表与审核决策。"""

    async def test_list_pending(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """列表默认待审：返回种子提案。"""
        await _seed(db_session)
        resp = await auth_client.post("/binding-sync/proposals/list", json={"page": 1, "page_size": 10})

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["total"] == 1
        assert data["items"][0]["roomid"] == "R_api"
        assert data["items"][0]["rule_desc"] == "code:高"

    async def test_approve_applies_binding(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """同意：绑定替换为推断负责人（owner 快照派生）, 提案 approved 记决策人。"""
        pid = await _seed(db_session)
        resp = await auth_client.post("/binding-sync/proposals/decide", json={"id": pid, "action": "approve"})

        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == "approved"
        bindings = (
            (
                await db_session.execute(
                    select(RoomBinding).where(RoomBinding.roomid == "R_api", RoomBinding.is_deleted == 0)
                )
            )
            .scalars()
            .all()
        )
        assert len(bindings) == 1
        room = (await db_session.execute(select(Room).where(Room.roomid == "R_api"))).scalars().first()
        assert room.owner_wx_user_id == "zhangzhigao"

    async def test_reject_keeps_binding(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """拒绝：绑定不变, 提案 rejected 留痕。"""
        pid = await _seed(db_session)
        resp = await auth_client.post("/binding-sync/proposals/decide", json={"id": pid, "action": "reject"})

        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == "rejected"
        bindings = (
            (
                await db_session.execute(
                    select(RoomBinding).where(RoomBinding.roomid == "R_api", RoomBinding.is_deleted == 0)
                )
            )
            .scalars()
            .all()
        )
        assert len(bindings) == 1 and bindings[0].target_id is not None

    async def test_decide_twice_rejected(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """重复决策已处理提案：400。"""
        pid = await _seed(db_session)
        await auth_client.post("/binding-sync/proposals/decide", json={"id": pid, "action": "approve"})
        resp = await auth_client.post("/binding-sync/proposals/decide", json={"id": pid, "action": "reject"})

        assert resp.status_code == 400


class TestRulesAndModeApi:
    """规则读写与模式/状态。"""

    async def test_rules_get_returns_default(self, auth_client: AsyncClient) -> None:
        """未配置：返回内置默认集。"""
        resp = await auth_client.post("/binding-sync/rules/get")

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["is_default"] is True
        assert len(data["rules"]) > 20  # 默认集含 4 前缀 + 5 包含 + 22 代号

    async def test_rules_save_and_roundtrip(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """保存自定义规则（含多人）：读回一致且 is_default=false。"""
        db_session.add(Staff(wx_user_id="wx_m", name="m", is_active=True))
        db_session.add(Staff(wx_user_id="wx_n", name="n", is_active=True))
        await db_session.flush()
        resp = await auth_client.post(
            "/binding-sync/rules/save",
            json={
                "rules": [
                    {"type": "code", "pattern": "刘", "staff": ["wx_m", "wx_n"]},
                    {"type": "prefix", "pattern": "【央厨", "staff": ["wx_m"]},
                ]
            },
        )

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["is_default"] is False
        assert data["rules"][0]["staff"] == ["wx_m", "wx_n"]

    async def test_rules_save_ghost_staff_rejected(self, auth_client: AsyncClient) -> None:
        """规则含离职/不存在账号：400 点名。"""
        resp = await auth_client.post(
            "/binding-sync/rules/save",
            json={"rules": [{"type": "code", "pattern": "刘", "staff": ["__ghost__"]}]},
        )

        assert resp.status_code == 400
        assert "__ghost__" in resp.json()["msg"]

    async def test_mode_save_invalid_rejected(self, auth_client: AsyncClient) -> None:
        """非法模式：400。"""
        resp = await auth_client.post("/binding-sync/mode/save", json={"mode": "fast"})
        assert resp.status_code == 400

    async def test_status(self, auth_client: AsyncClient, db_session: AsyncSession) -> None:
        """状态：默认 review + 待审计数 + 默认规则标记。"""
        await _seed(db_session)
        resp = await auth_client.post("/binding-sync/status")

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["mode"] == "review"
        assert data["pending_count"] == 1
        assert data["is_default_rules"] is True
