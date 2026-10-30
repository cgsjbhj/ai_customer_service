#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: f0a1b2c3d4e5_add_reply_timeout_events.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 超时提醒规则化 — 新建 reply_timeout_events 表（按人提醒留痕 + 回复状态回填）

"""add reply_timeout_events

Revision ID: f0a1b2c3d4e5
Revises: e0f1a2b3c4d5
Create Date: 2026-10-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f0a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "e0f1a2b3c4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reply_timeout_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("roomid", sa.String(length=255), nullable=False, comment="企微群聊 ID"),
        sa.Column("room_name", sa.String(length=255), nullable=True, comment="群名快照"),
        sa.Column("first_msgid", sa.String(length=128), nullable=False, comment="回合首条消息 msgid"),
        sa.Column("first_at", sa.BigInteger(), nullable=False, comment="首条客户消息毫秒时间戳"),
        sa.Column("excerpt", sa.String(length=255), nullable=True, comment="问题摘要"),
        sa.Column("staff_wx_id", sa.String(length=64), nullable=False, comment="被提醒负责人 wx"),
        sa.Column("staff_name", sa.String(length=64), nullable=True, comment="负责人姓名快照"),
        sa.Column("rule_name", sa.String(length=64), nullable=False, comment="命中规则名"),
        sa.Column("threshold_seconds", sa.Integer(), nullable=False, comment="生效阈值秒"),
        sa.Column("reminded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False, comment="提醒时间"),
        sa.Column("status", sa.String(length=16), nullable=False, comment="pending_reply/replied"),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True, comment="回复时间"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_deleted", sa.Integer(), nullable=False, comment="逻辑删除: 0=未删除, 1=已删除"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reply_timeout_events")),
    )
    op.create_index(op.f("ix_reply_timeout_events_roomid"), "reply_timeout_events", ["roomid"])
    op.create_index(op.f("ix_reply_timeout_events_staff_wx_id"), "reply_timeout_events", ["staff_wx_id"])
    op.create_index(op.f("ix_reply_timeout_events_status"), "reply_timeout_events", ["status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_reply_timeout_events_status"), table_name="reply_timeout_events")
    op.drop_index(op.f("ix_reply_timeout_events_staff_wx_id"), table_name="reply_timeout_events")
    op.drop_index(op.f("ix_reply_timeout_events_roomid"), table_name="reply_timeout_events")
    op.drop_table("reply_timeout_events")
