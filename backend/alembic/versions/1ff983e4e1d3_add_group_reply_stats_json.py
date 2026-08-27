"""add_group_reply_stats_json

Revision ID: 1ff983e4e1d3
Revises: 79e7e963fa8a
Create Date: 2026-08-25 21:12:36.154338

说明: autogenerate 原始产出包含大量本地库漂移噪音(误删 room_staff_bindings、注释/约束 diff),
已手工裁剪为仅新增 chat_analysis_reports.group_reply_stats_json 一列。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1ff983e4e1d3"
down_revision: Union[str, Sequence[str], None] = "79e7e963fa8a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "group_reply_stats_json",
            sa.JSON(),
            nullable=True,
            comment="员工群回复统计（全群口径：回复量(群)/发送消息总数）",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chat_analysis_reports", "group_reply_stats_json")
