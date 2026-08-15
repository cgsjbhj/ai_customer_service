"""add client column to conversations

Revision ID: a1b2c3d4e5f6
Revises: 98e3fb43ca12
Create Date: 2026-08-14 18:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "98e3fb43ca12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """为 conversations 表新增 client 列 (平台级来源标识)。"""
    op.add_column(
        "conversations",
        sa.Column("client", sa.String(64), nullable=False, server_default=""),
    )


def downgrade() -> None:
    """移除 conversations 表 client 列。"""
    op.drop_column("conversations", "client")
