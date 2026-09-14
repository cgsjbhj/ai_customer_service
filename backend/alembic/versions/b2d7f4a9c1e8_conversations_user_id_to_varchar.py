"""conversations_user_id_to_varchar

Revision ID: b2d7f4a9c1e8
Revises: 1ff983e4e1d3
Create Date: 2026-09-08 21:30:00.000000

说明: webhook 模式需将外部会话 ID 原值 (如 R:10742606173158961) 落库为 conversations.user_id,
Integer(int32) 会溢出 (asyncpg DataError), 改为 VARCHAR(64)。
列变更为事实单向: 一旦写入 'R:...' 行, downgrade 无法执行。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2d7f4a9c1e8"
down_revision: Union[str, Sequence[str], None] = "1ff983e4e1d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "conversations",
        "user_id",
        existing_type=sa.Integer(),
        type_=sa.String(length=64),
        postgresql_using="user_id::text",
        existing_nullable=False,
        comment="会话归属 ID 字符串 (webhook=外部会话 ID 原值 / JWT=str(users.id))",
    )


def downgrade() -> None:
    """Downgrade schema (受限: 仅当列内全部为纯数字或为空时可执行)."""
    op.alter_column(
        "conversations",
        "user_id",
        existing_type=sa.String(length=64),
        type_=sa.Integer(),
        postgresql_using="user_id::integer",
        existing_nullable=False,
        comment="用户 ID (逻辑关联)",
    )
