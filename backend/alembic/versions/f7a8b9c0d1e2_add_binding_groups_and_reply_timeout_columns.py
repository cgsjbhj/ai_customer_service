"""add binding_groups and staff shift / reply event timeout columns

Revision ID: f7a8b9c0d1e2
Revises: 98e3fb43ca12
Create Date: 2026-08-13 19:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "98e3fb43ca12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """建绑定组聚合根三表；staffs 加 shift；reply_events 加 responsibility_mode/assignment_time_slot/is_timeout。"""
    # 1) 绑定组聚合根
    op.create_table(
        "binding_groups",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False, comment="绑定组名称"),
        sa.Column(
            "time_slot",
            sa.String(length=16),
            nullable=False,
            server_default="all",
            comment="值班时段 day/evening/all",
        ),
        sa.Column(
            "mode",
            sa.String(length=16),
            nullable=False,
            server_default="auto",
            comment="负责模式 auto/exclusive/shared",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="是否启用",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_binding_groups_is_active", "binding_groups", ["is_active"])
    # 同名活跃组唯一（软删行不受限）: 防并发/重复导入造出重名, 与 binding_group.py 模型一致
    op.create_index(
        "uq_binding_groups_active_name",
        "binding_groups",
        ["name"],
        unique=True,
        postgresql_where=sa.text("is_deleted = 0"),
    )

    # 2) 绑定组成员
    op.create_table(
        "binding_group_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "binding_group_id", sa.Integer(), nullable=False, comment="所属绑定组 ID"
        ),
        sa.Column("staff_id", sa.Integer(), nullable=False, comment="员工 ID"),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["binding_group_id"],
            ["binding_groups.id"],
            ondelete="CASCADE",
            name="fk_binding_group_members_group",
        ),
        sa.ForeignKeyConstraint(
            ["staff_id"],
            ["staffs.id"],
            ondelete="CASCADE",
            name="fk_binding_group_members_staff",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "binding_group_id", "staff_id", name="uq_binding_group_members_group_staff"
        ),
    )
    op.create_index(
        "ix_binding_group_members_binding_group_id",
        "binding_group_members",
        ["binding_group_id"],
    )
    op.create_index(
        "ix_binding_group_members_staff_id", "binding_group_members", ["staff_id"]
    )

    # 3) 绑定组群
    op.create_table(
        "binding_group_rooms",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "binding_group_id", sa.Integer(), nullable=False, comment="所属绑定组 ID"
        ),
        sa.Column(
            "roomid", sa.String(length=255), nullable=False, comment="企微群聊 ID"
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["binding_group_id"],
            ["binding_groups.id"],
            ondelete="CASCADE",
            name="fk_binding_group_rooms_group",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "binding_group_id", "roomid", name="uq_binding_group_rooms_group_room"
        ),
    )
    op.create_index(
        "ix_binding_group_rooms_binding_group_id",
        "binding_group_rooms",
        ["binding_group_id"],
    )
    op.create_index("ix_binding_group_rooms_roomid", "binding_group_rooms", ["roomid"])

    # 4) staffs 加 shift 展示标签
    op.add_column(
        "staffs",
        sa.Column(
            "shift",
            sa.String(length=16),
            nullable=True,
            comment="班次展示标签 day/evening/both",
        ),
    )

    # 5) reply_events 加快照与超时标记（bucket 保留为遗留字段，新评价不再依赖）
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "responsibility_mode",
            sa.String(length=16),
            nullable=True,
            comment="负责模式快照 exclusive/shared",
        ),
    )
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "assignment_time_slot",
            sa.String(length=16),
            nullable=True,
            comment="命中值班时段快照 day/evening/all",
        ),
    )
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "is_timeout",
            sa.Boolean(),
            nullable=True,
            comment="是否超时（基于单一阈值）",
        ),
    )
    op.create_index(
        "ix_chat_analysis_reply_events_is_timeout",
        "chat_analysis_reply_events",
        ["is_timeout"],
    )
    op.create_index(
        "ix_chat_analysis_reply_events_responsibility_mode",
        "chat_analysis_reply_events",
        ["responsibility_mode"],
    )
    # 6) reply_events 加 assigned_staff_id（独占群未回复归个人）
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "assigned_staff_id",
            sa.Integer(),
            nullable=True,
            comment="指派负责人员工 ID 快照（独占未回复归个人）",
        ),
    )
    op.create_foreign_key(
        "fk_chat_analysis_reply_events_assigned_staff",
        "chat_analysis_reply_events",
        "staffs",
        ["assigned_staff_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_chat_analysis_reply_events_assigned_staff_id",
        "chat_analysis_reply_events",
        ["assigned_staff_id"],
    )


def downgrade() -> None:
    """回退绑定组表与新增列。"""
    op.drop_index(
        "ix_chat_analysis_reply_events_assigned_staff_id",
        table_name="chat_analysis_reply_events",
    )
    op.drop_constraint(
        "fk_chat_analysis_reply_events_assigned_staff",
        "chat_analysis_reply_events",
        type_="foreignkey",
    )
    op.drop_column("chat_analysis_reply_events", "assigned_staff_id")
    op.drop_index(
        "ix_chat_analysis_reply_events_responsibility_mode",
        table_name="chat_analysis_reply_events",
    )
    op.drop_index(
        "ix_chat_analysis_reply_events_is_timeout",
        table_name="chat_analysis_reply_events",
    )
    op.drop_column("chat_analysis_reply_events", "is_timeout")
    op.drop_column("chat_analysis_reply_events", "assignment_time_slot")
    op.drop_column("chat_analysis_reply_events", "responsibility_mode")
    op.drop_column("staffs", "shift")
    op.drop_index("ix_binding_group_rooms_roomid", table_name="binding_group_rooms")
    op.drop_index(
        "ix_binding_group_rooms_binding_group_id", table_name="binding_group_rooms"
    )
    op.drop_table("binding_group_rooms")
    op.drop_index(
        "ix_binding_group_members_staff_id", table_name="binding_group_members"
    )
    op.drop_index(
        "ix_binding_group_members_binding_group_id", table_name="binding_group_members"
    )
    op.drop_table("binding_group_members")
    op.drop_index("ix_binding_groups_is_active", table_name="binding_groups")
    op.drop_index("uq_binding_groups_active_name", table_name="binding_groups")
    op.drop_table("binding_groups")
