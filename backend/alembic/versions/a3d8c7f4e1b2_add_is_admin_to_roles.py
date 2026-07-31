"""add is_admin to roles

Revision ID: a3d8c7f4e1b2
Revises: 3ff08dd2c1bb
Create Date: 2026-07-08 18:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a3d8c7f4e1b2"
down_revision: Union[str, Sequence[str], None] = "3ff08dd2c1bb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. 新增 is_admin 列 (Boolean, NOT NULL, server_default False)
    op.add_column(
        "roles",
        sa.Column(
            "is_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="是否管理员角色",
        ),
    )
    # 2. 数据迁移: 将 code='admin' 的角色置为 is_admin=True
    op.execute("UPDATE roles SET is_admin = true WHERE code = 'admin'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("roles", "is_admin")
