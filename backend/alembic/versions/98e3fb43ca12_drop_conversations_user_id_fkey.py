"""drop conversations_user_id_fkey

Revision ID: 98e3fb43ca12
Revises: 298e3fb43ca1
Create Date: 2026-08-04 18:30:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "98e3fb43ca12"
down_revision: Union[str, Sequence[str], None] = "298e3fb43ca1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """移除 user_id 外键约束，改为逻辑关联。"""
    op.drop_constraint(
        "conversations_user_id_fkey", "conversations", type_="foreignkey"
    )


def downgrade() -> None:
    """恢复 user_id 外键约束。"""
    op.create_foreign_key(
        "conversations_user_id_fkey",
        "conversations",
        "users",
        ["user_id"],
        ["id"],
    )
