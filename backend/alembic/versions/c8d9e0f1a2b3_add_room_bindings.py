#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: c8d9e0f1a2b3_add_room_bindings.py
# @Author: 万思磊
# @Date: 2026/10/20
# @Desc: 统一群绑定 — 新建 room_bindings 表（群↔员工/部门单层绑定，配对口径权威来源）

"""add room_bindings

Revision ID: c8d9e0f1a2b3
Revises: a7c8d9e0f1a2
Create Date: 2026-10-20

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, Sequence[str], None] = "a7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "room_bindings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("roomid", sa.String(length=255), nullable=False, comment="企微群聊 ID"),
        sa.Column("target_type", sa.String(length=16), nullable=False, comment="绑定目标类型 staff/department"),
        sa.Column("target_id", sa.Integer(), nullable=False, comment="员工 ID 或部门 ID（按 target_type 解释）"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_deleted", sa.Integer(), nullable=False, comment="逻辑删除: 0=未删除, 1=已删除"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_room_bindings")),
        sa.UniqueConstraint("roomid", "target_type", "target_id", name="uq_room_bindings_room_target"),
    )
    op.create_index(op.f("ix_room_bindings_roomid"), "room_bindings", ["roomid"])
    op.create_index(op.f("ix_room_bindings_target_id"), "room_bindings", ["target_id"])
    # 报告绑定覆盖率治理：未绑定活跃群清单
    op.add_column(
        "chat_analysis_reports",
        sa.Column("unbound_rooms_json", sa.JSON(), nullable=True, comment="绑定覆盖率治理：未绑定活跃群清单"),
    )


def downgrade() -> None:
    op.drop_column("chat_analysis_reports", "unbound_rooms_json")
    op.drop_index(op.f("ix_room_bindings_target_id"), table_name="room_bindings")
    op.drop_index(op.f("ix_room_bindings_roomid"), table_name="room_bindings")
    op.drop_table("room_bindings")
