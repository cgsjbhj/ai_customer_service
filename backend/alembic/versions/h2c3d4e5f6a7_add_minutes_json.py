#!/usr/bin/env python
# -*- coding: UTF-8 -*-
"""add_minutes_json

Revision ID: h2c3d4e5f6a7
Revises: g1b2c3d4e5f6
Create Date: 2026-11-04 17:00:00.000000

说明: 聊天分析报告新增「实施/回访纪要」列（minutes_json：按实施组分块的条目 + 五段式点评 +
零提交统计，day 槽承载；spec: report-minutes-sections）。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "h2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "g1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "minutes_json",
            sa.JSON(),
            nullable=True,
            comment="实施/回访纪要（按实施组分块的条目+五段点评+零提交统计，day 槽承载）",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chat_analysis_reports", "minutes_json")
