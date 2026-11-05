#!/usr/bin/env python
# -*- coding: UTF-8 -*-
"""add_implementation_groups

Revision ID: g1b2c3d4e5f6
Revises: f0a1b2c3d4e5
Create Date: 2026-11-04 16:00:00.000000

说明: 新增实施组两表（implementation_groups / implementation_group_members，
spec: report-minutes-sections / implementation-group），用于实施/回访纪要的按组归属与分块展示。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "g1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "f0a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "implementation_groups",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False, comment="实施组名称"),
        sa.Column("is_active", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            comment="逻辑删除: 0=未删除, 1=已删除",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_implementation_groups_active_name",
        "implementation_groups",
        ["name"],
        unique=True,
        postgresql_where=sa.text("is_deleted = 0"),
    )
    op.create_table(
        "implementation_group_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "implementation_group_id",
            sa.Integer(),
            sa.ForeignKey("implementation_groups.id", ondelete="CASCADE"),
            nullable=False,
            comment="所属实施组 ID",
        ),
        sa.Column(
            "staff_id",
            sa.Integer(),
            sa.ForeignKey("staffs.id", ondelete="CASCADE"),
            nullable=False,
            comment="员工 ID",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            comment="逻辑删除: 0=未删除, 1=已删除",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("implementation_group_id", "staff_id", name="uq_ig_members_group_staff"),
    )
    op.create_index(
        op.f("ix_implementation_group_members_implementation_group_id"),
        "implementation_group_members",
        ["implementation_group_id"],
    )
    op.create_index(
        op.f("ix_implementation_group_members_staff_id"),
        "implementation_group_members",
        ["staff_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_implementation_group_members_staff_id"), table_name="implementation_group_members")
    op.drop_index(
        op.f("ix_implementation_group_members_implementation_group_id"),
        table_name="implementation_group_members",
    )
    op.drop_table("implementation_group_members")
    op.drop_index("uq_implementation_groups_active_name", table_name="implementation_groups")
    op.drop_table("implementation_groups")
