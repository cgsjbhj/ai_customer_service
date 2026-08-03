"""store unmatched responder wecom user id

Revision ID: 06a7b8c9d0e1
Revises: f5a6b7c8d9e0
Create Date: 2026-08-03
"""

from alembic import op
import sqlalchemy as sa

revision = "06a7b8c9d0e1"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_analysis_reply_events",
        sa.Column(
            "responder_wx_user_id",
            sa.String(length=255),
            nullable=True,
            comment="人工回复人企微 userid",
        ),
    )


def downgrade() -> None:
    op.drop_column("chat_analysis_reply_events", "responder_wx_user_id")
