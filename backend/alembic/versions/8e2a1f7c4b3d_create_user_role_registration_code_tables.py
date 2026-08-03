"""create user role registration code tables

Revision ID: 8e2a1f7c4b3d
Revises: 97853cdcd3b3
Create Date: 2026-07-07 19:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8e2a1f7c4b3d"
down_revision: Union[str, Sequence[str], None] = "97853cdcd3b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 角色表
    op.create_table(
        "roles",
        sa.Column("name", sa.String(length=64), nullable=False, comment="角色名称"),
        sa.Column("code", sa.String(length=32), nullable=False, comment="角色编码"),
        sa.Column(
            "description", sa.String(length=255), nullable=True, comment="角色描述"
        ),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    # 用户表
    op.create_table(
        "users",
        sa.Column("username", sa.String(length=64), nullable=False, comment="用户名"),
        sa.Column(
            "password_hash", sa.String(length=255), nullable=False, comment="密码哈希"
        ),
        sa.Column("email", sa.String(length=255), nullable=True, comment="邮箱"),
        sa.Column("is_active", sa.Boolean(), nullable=False, comment="是否启用"),
        sa.Column("role_id", sa.Integer(), nullable=True, comment="角色 id"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_users_role_id", "users", ["role_id"], unique=False)
    # 注册码表
    op.create_table(
        "registration_codes",
        sa.Column("code", sa.String(length=64), nullable=False, comment="注册码"),
        sa.Column(
            "status", sa.Integer(), nullable=False, comment="状态: 0=未使用, 1=已使用"
        ),
        sa.Column("used_by", sa.Integer(), nullable=True, comment="使用者用户 id"),
        sa.Column(
            "used_at", sa.DateTime(timezone=True), nullable=True, comment="使用时间"
        ),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["used_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index(
        "ix_registration_codes_status", "registration_codes", ["status"], unique=False
    )
    op.create_index(
        "ix_registration_codes_used_by", "registration_codes", ["used_by"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_registration_codes_used_by", table_name="registration_codes")
    op.drop_index("ix_registration_codes_status", table_name="registration_codes")
    op.drop_table("registration_codes")
    op.drop_index("ix_users_role_id", table_name="users")
    op.drop_table("users")
    op.drop_table("roles")
