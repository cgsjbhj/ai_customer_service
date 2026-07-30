"""recreate collection_tracker table

Revision ID: 49a0067e435e
Revises: 61c5a1e22b0b
Create Date: 2026-07-16 20:03:47.589599

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '49a0067e435e'
down_revision: Union[str, Sequence[str], None] = '61c5a1e22b0b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # collection_tracker 表已由 04657000810a 创建，且表结构与本 migration 目标一致，
    # 故跳过创建，避免 DuplicateTableError 及数据丢失。
    pass


def downgrade() -> None:
    """Downgrade schema."""
    # upgrade 未做任何变更，downgrade 对称跳过。
    pass
