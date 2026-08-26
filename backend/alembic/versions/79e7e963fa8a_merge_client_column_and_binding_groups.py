"""merge client column and binding groups

Revision ID: 79e7e963fa8a
Revises: a1b2c3d4e5f6, f7a8b9c0d1e2
Create Date: 2026-08-15 23:02:59.138273

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "79e7e963fa8a"
down_revision: Union[str, Sequence[str], None] = ("a1b2c3d4e5f6", "f7a8b9c0d1e2")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
