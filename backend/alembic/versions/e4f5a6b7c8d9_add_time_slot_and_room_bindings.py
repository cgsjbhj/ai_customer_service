"""add time_slot and room_staff_bindings

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-07-31 02:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d3e4f5a6b7c8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1) chat_analysis_reports 增加 time_slot 列，默认 day（兼容历史数据）
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "time_slot",
            sa.String(length=16),
            nullable=False,
            server_default="day",
            comment="时段：day(09:00-18:30) / evening(18:30-21:00)",
        ),
    )
    # 2) 唯一约束 (report_date) → (report_date, time_slot)
    op.drop_constraint(
        "uq_chat_analysis_reports_report_date", "chat_analysis_reports", type_="unique"
    )
    op.create_unique_constraint(
        "uq_chat_analysis_reports_date_slot",
        "chat_analysis_reports",
        ["report_date", "time_slot"],
    )
    # 2.1) 事件表也加 time_slot，区分同一天两槽事件
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "time_slot",
            sa.String(length=16),
            nullable=False,
            server_default="day",
            comment="时段 day/evening",
        ),
    )

    # 3) 新建群-员工绑定表
    op.create_table(
        "room_staff_bindings",
        sa.Column(
            "roomid",
            sa.String(length=255),
            nullable=False,
            comment="企微群聊 ID（唯一）",
        ),
        sa.Column(
            "room_name", sa.String(length=255), nullable=True, comment="群名快照"
        ),
        sa.Column("staff_id", sa.Integer(), nullable=False, comment="绑定员工 ID"),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="是否生效",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除",
        ),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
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
            ["staff_id"],
            ["staffs.id"],
            ondelete="CASCADE",
            name="fk_room_staff_bindings_staff",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("roomid", name="uq_room_staff_bindings_roomid"),
    )
    op.create_index(
        "ix_room_staff_bindings_staff_id", "room_staff_bindings", ["staff_id"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_room_staff_bindings_staff_id", table_name="room_staff_bindings")
    op.drop_table("room_staff_bindings")
    op.drop_column("chat_analysis_reply_events", "time_slot")
    op.drop_constraint(
        "uq_chat_analysis_reports_date_slot", "chat_analysis_reports", type_="unique"
    )
    op.create_unique_constraint(
        "uq_chat_analysis_reports_report_date", "chat_analysis_reports", ["report_date"]
    )
    op.drop_column("chat_analysis_reports", "time_slot")
