"""rooms table (replace room_staff_bindings)

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-07-31 03:00:00.000000

负责人直接挂在 rooms 表上（owner_staff_id + owner_wx_user_id + owner_name 快照），
废弃 room_staff_bindings。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, Sequence[str], None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1) 废弃 room_staff_bindings
    op.drop_index("ix_room_staff_bindings_staff_id", table_name="room_staff_bindings")
    op.drop_table("room_staff_bindings")

    # 2) 新建 rooms 主数据表（含负责人快照）
    op.create_table(
        "rooms",
        sa.Column(
            "roomid",
            sa.String(length=255),
            nullable=False,
            comment="企微群聊 ID（唯一）",
        ),
        sa.Column("room_name", sa.String(length=255), nullable=True, comment="群名"),
        sa.Column(
            "owner_staff_id", sa.Integer(), nullable=True, comment="负责人员工 ID"
        ),
        sa.Column(
            "owner_wx_user_id",
            sa.String(length=64),
            nullable=True,
            comment="负责人企微 userid 快照",
        ),
        sa.Column(
            "owner_name", sa.String(length=64), nullable=True, comment="负责人姓名快照"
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
            ["owner_staff_id"],
            ["staffs.id"],
            ondelete="SET NULL",
            name="fk_rooms_owner_staff",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("roomid", name="uq_rooms_roomid"),
    )
    op.create_index("ix_rooms_owner_staff_id", "rooms", ["owner_staff_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_rooms_owner_staff_id", table_name="rooms")
    op.drop_table("rooms")
    op.create_table(
        "room_staff_bindings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("roomid", sa.String(length=255), nullable=False),
        sa.Column("room_name", sa.String(length=255), nullable=True),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("is_deleted", sa.Integer(), nullable=False, server_default="0"),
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
