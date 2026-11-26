#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: 4620db1bfb92_add_knowledges_content_md5_index.py
# @Author: 金松
# @Date: 2026/11/25
# @Desc: knowledges.content_md5 新增 BTREE 索引迁移 (并发建索引)
"""add knowledges content_md5 index

Revision ID: 4620db1bfb92
Revises: h2c3d4e5f6a7
Create Date: 2026-11-25 14:07:57.348711

说明: knowledges.content_md5 新增 BTREE 索引 (模型 index=True 对齐),
查重查询从全表扫描走索引。用 CREATE INDEX CONCURRENTLY 允许建索引期间继续读写
(生产表可能大), 因此放 autocommit_block 内执行 (spec: knowledge-qa-manage D9)。
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4620db1bfb92"
down_revision: Union[str, Sequence[str], None] = "h2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Upgrade schema.
    :return: None
    :rtype: None
    """
    # 并发建索引不能在事务内执行, 切 autocommit 块
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_knowledges_content_md5",
            "knowledges",
            ["content_md5"],
            unique=False,
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    """
    Downgrade schema.
    :return: None
    :rtype: None
    """
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_knowledges_content_md5",
            table_name="knowledges",
            postgresql_concurrently=True,
        )
