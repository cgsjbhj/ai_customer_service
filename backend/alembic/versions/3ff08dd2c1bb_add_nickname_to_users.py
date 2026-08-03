"""add nickname to users

Revision ID: 3ff08dd2c1bb
Revises: d0e5812e1499
Create Date: 2026-07-08 10:52:21.882474

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3ff08dd2c1bb"
down_revision: Union[str, Sequence[str], None] = "d0e5812e1499"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. 先添加可空列
    op.add_column(
        "users",
        sa.Column("nickname", sa.String(length=64), nullable=True, comment="昵称"),
    )
    # 2. 已有行用 username 填充
    op.execute("UPDATE users SET nickname = username WHERE nickname IS NULL")
    # 3. 设为 NOT NULL
    op.alter_column("users", "nickname", existing_type=sa.String(64), nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "nickname")
