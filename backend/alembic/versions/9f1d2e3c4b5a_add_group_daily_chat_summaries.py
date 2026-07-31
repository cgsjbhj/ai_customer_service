"""add group daily chat summaries

Revision ID: 9f1d2e3c4b5a
Revises: 49a0067e435e
Create Date: 2026-07-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "9f1d2e3c4b5a"
down_revision: Union[str, Sequence[str], None] = "49a0067e435e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "group_daily_chat_summaries",
        sa.Column("collect_date", sa.Date(), nullable=False, comment="采集日期"),
        sa.Column(
            "roomid", sa.String(length=255), nullable=False, comment="企微群聊 ID"
        ),
        sa.Column(
            "room_name", sa.String(length=255), nullable=True, comment="群名称快照"
        ),
        sa.Column(
            "source_message_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="源消息数",
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
            comment="源消息 SHA-256 指纹",
        ),
        sa.Column("summary_json", sa.JSON(), nullable=True, comment="结构化摘要"),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
            comment="摘要状态",
        ),
        sa.Column(
            "retry_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="当前指纹失败次数",
        ),
        sa.Column("last_error", sa.Text(), nullable=True, comment="安全失败原因"),
        sa.Column(
            "model_name", sa.String(length=255), nullable=True, comment="实际模型名称"
        ),
        sa.Column(
            "prompt_version",
            sa.String(length=32),
            nullable=False,
            server_default="v1",
            comment="提示词版本",
        ),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="生成时间",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除: 0=未删除, 1=已删除",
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "collect_date", "roomid", name="uq_group_daily_chat_summary_date_room"
        ),
    )
    op.create_index(
        "ix_group_daily_chat_summaries_collect_date",
        "group_daily_chat_summaries",
        ["collect_date"],
    )
    op.create_index(
        "ix_group_daily_chat_summaries_status", "group_daily_chat_summaries", ["status"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_group_daily_chat_summaries_status", table_name="group_daily_chat_summaries"
    )
    op.drop_index(
        "ix_group_daily_chat_summaries_collect_date",
        table_name="group_daily_chat_summaries",
    )
    op.drop_table("group_daily_chat_summaries")
