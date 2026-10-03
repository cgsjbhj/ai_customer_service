"""add_requirement_analysis_json

Revision ID: a7c8d9e0f1a2
Revises: b2d7f4a9c1e8
Create Date: 2026-09-23 09:40:00.000000

说明: 聊天分析报告新增「需求分析清单」列（LLM 提炼可排期需求，按部门组归类）；
仅手工新增 chat_analysis_reports.requirement_analysis_json 一列，
demand_analysis_json 保留历史数据不动（代码停写）。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c8d9e0f1a2"
down_revision: Union[str, Sequence[str], None] = "b2d7f4a9c1e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "requirement_analysis_json",
            sa.JSON(),
            nullable=True,
            comment="需求分析清单（LLM 提炼可排期需求，按部门组归类，P1-P3 优先级）",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chat_analysis_reports", "requirement_analysis_json")
