"""add report_markdown column

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-07-31 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "report_markdown",
            sa.Text(),
            nullable=True,
            comment="报告 Markdown 全文（供下载）",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chat_analysis_reports", "report_markdown")
