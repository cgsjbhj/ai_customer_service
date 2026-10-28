#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: d9e0f1a2b3c4_add_system_configs.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置 — 新建 system_configs 表（键值热生效，首个配置项为超时提醒开关/阈值）

"""add system_configs

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-10-27

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d9e0f1a2b3c4"
down_revision: Union[str, Sequence[str], None] = "c8d9e0f1a2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "system_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False, comment="配置键"),
        sa.Column("value", sa.Text(), nullable=False, comment="配置值 JSON 字符串"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="配置说明"),
        sa.Column("updated_by", sa.String(length=64), nullable=True, comment="最后变更人"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_deleted", sa.Integer(), nullable=False, comment="逻辑删除: 0=未删除, 1=已删除"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_system_configs")),
    )
    op.create_index(op.f("ix_system_configs_key"), "system_configs", ["key"])
    # 同名活跃键唯一（软删行不受限, 便于键复用/复活, 同 binding_groups 先例）
    op.create_index(
        "uq_system_configs_active_key",
        "system_configs",
        ["key"],
        unique=True,
        postgresql_where=sa.text("is_deleted = 0"),
    )


def downgrade() -> None:
    op.drop_index("uq_system_configs_active_key", table_name="system_configs")
    op.drop_index(op.f("ix_system_configs_key"), table_name="system_configs")
    op.drop_table("system_configs")
