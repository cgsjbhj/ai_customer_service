#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: e0f1a2b3c4d5_add_binding_change_proposals.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定自动维护 — 新建 binding_change_proposals 表（群名变更→绑定漂移的待审提案）

"""add binding_change_proposals

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
Create Date: 2026-10-29

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e0f1a2b3c4d5"
down_revision: Union[str, Sequence[str], None] = "d9e0f1a2b3c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "binding_change_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("roomid", sa.String(length=255), nullable=False, comment="企微群聊 ID"),
        sa.Column("old_room_name", sa.String(length=255), nullable=True, comment="旧群名"),
        sa.Column("new_room_name", sa.String(length=255), nullable=True, comment="新群名"),
        sa.Column("current_binding", sa.Text(), nullable=False, comment="当前绑定 wx 列表 JSON"),
        sa.Column("inferred_binding", sa.Text(), nullable=False, comment="推断绑定 wx 列表 JSON"),
        sa.Column("rule_desc", sa.String(length=64), nullable=False, comment="命中规则描述"),
        sa.Column("source", sa.String(length=16), nullable=False, comment="触发源 rename/daily/auto"),
        sa.Column("status", sa.String(length=16), nullable=False, comment="pending/approved/rejected"),
        sa.Column("decided_by", sa.String(length=64), nullable=True, comment="决策人"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True, comment="决策时间"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_deleted", sa.Integer(), nullable=False, comment="逻辑删除: 0=未删除, 1=已删除"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_binding_change_proposals")),
    )
    op.create_index(op.f("ix_binding_change_proposals_roomid"), "binding_change_proposals", ["roomid"])
    op.create_index(op.f("ix_binding_change_proposals_status"), "binding_change_proposals", ["status"])
    # 同群至多一条待审提案（软删行不受限）
    op.create_index(
        "uq_binding_change_proposals_pending_room",
        "binding_change_proposals",
        ["roomid"],
        unique=True,
        postgresql_where=sa.text("status = 'pending' AND is_deleted = 0"),
    )


def downgrade() -> None:
    op.drop_index("uq_binding_change_proposals_pending_room", table_name="binding_change_proposals")
    op.drop_index(op.f("ix_binding_change_proposals_status"), table_name="binding_change_proposals")
    op.drop_index(op.f("ix_binding_change_proposals_roomid"), table_name="binding_change_proposals")
    op.drop_table("binding_change_proposals")
