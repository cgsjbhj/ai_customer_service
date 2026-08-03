"""add chat analysis report tables

Revision ID: b1c2d3e4f5a6
Revises: 9f1d2e3c4b5a
Create Date: 2026-07-31 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "9f1d2e3c4b5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # ---------- departments ----------
    op.create_table(
        "departments",
        sa.Column(
            "name", sa.String(length=64), nullable=False, comment="部门名称（唯一）"
        ),
        sa.Column(
            "code", sa.String(length=32), nullable=True, comment="部门代码（可选）"
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="展示排序",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="是否启用",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除: 0=未删除, 1=已删除",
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
        sa.UniqueConstraint("name", name="uq_departments_name"),
    )
    op.create_index("ix_departments_name", "departments", ["name"])

    # ---------- staffs ----------
    op.create_table(
        "staffs",
        sa.Column(
            "wx_user_id",
            sa.String(length=64),
            nullable=False,
            comment="企微 userid（唯一）",
        ),
        sa.Column("name", sa.String(length=64), nullable=False, comment="员工姓名"),
        sa.Column("department_id", sa.Integer(), nullable=True, comment="所属部门 ID"),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="是否在职",
        ),
        sa.Column(
            "employee_no", sa.String(length=64), nullable=True, comment="工号（可选）"
        ),
        sa.Column("joined_at", sa.Date(), nullable=True, comment="入职日期（可选）"),
        sa.Column(
            "remark", sa.String(length=255), nullable=True, comment="备注（可选）"
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除: 0=未删除, 1=已删除",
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
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            ondelete="RESTRICT",
            name="fk_staffs_department",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wx_user_id", name="uq_staffs_wx_user_id"),
    )
    op.create_index("ix_staffs_department_id", "staffs", ["department_id"])
    op.create_index("ix_staffs_name", "staffs", ["name"])

    # ---------- chat_analysis_reports ----------
    op.create_table(
        "chat_analysis_reports",
        sa.Column("report_date", sa.Date(), nullable=False, comment="报告日期（唯一）"),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
            comment="报告状态",
        ),
        sa.Column(
            "source_fingerprint",
            sa.String(length=64),
            nullable=False,
            comment="源消息 SHA-256 指纹",
        ),
        sa.Column(
            "scan_window_start",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="扫描下界",
        ),
        sa.Column(
            "scan_window_end",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="扫描上界",
        ),
        sa.Column("overview_json", sa.JSON(), nullable=True, comment="一览图 KPI"),
        sa.Column(
            "staff_snapshot_json",
            sa.JSON(),
            nullable=True,
            comment="员工时效分布（按部门分组）",
        ),
        sa.Column(
            "customer_volume_json", sa.JSON(), nullable=True, comment="客户咨询量 TOP N"
        ),
        sa.Column("topics_json", sa.JSON(), nullable=True, comment="主题分布"),
        sa.Column(
            "unresolved_json", sa.JSON(), nullable=True, comment="未解决问题转需求"
        ),
        sa.Column(
            "compliments_json", sa.JSON(), nullable=True, comment="表扬/批评分析"
        ),
        sa.Column(
            "model_name", sa.String(length=255), nullable=True, comment="实际模型名"
        ),
        sa.Column(
            "prompt_version",
            sa.String(length=32),
            nullable=False,
            server_default="v1",
            comment="提示词版本",
        ),
        sa.Column(
            "retry_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="当前指纹失败次数",
        ),
        sa.Column("last_error", sa.Text(), nullable=True, comment="安全失败原因"),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="生成完成时间",
        ),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除: 0=未删除, 1=已删除",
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
        sa.UniqueConstraint("report_date", name="uq_chat_analysis_reports_report_date"),
    )
    op.create_index(
        "ix_chat_analysis_reports_report_date", "chat_analysis_reports", ["report_date"]
    )
    op.create_index(
        "ix_chat_analysis_reports_status", "chat_analysis_reports", ["status"]
    )

    # ---------- chat_analysis_reply_events ----------
    op.create_table(
        "chat_analysis_reply_events",
        sa.Column("report_date", sa.Date(), nullable=False, comment="报告日期"),
        sa.Column("roomid", sa.String(length=255), nullable=False, comment="群 ID"),
        sa.Column(
            "room_name", sa.String(length=255), nullable=True, comment="群名快照"
        ),
        sa.Column(
            "customer_wx_user_id",
            sa.String(length=64),
            nullable=False,
            comment="客户企微 userid",
        ),
        sa.Column(
            "customer_name", sa.String(length=255), nullable=True, comment="客户名快照"
        ),
        sa.Column(
            "question_msgid",
            sa.String(length=255),
            nullable=False,
            comment="客户问题消息 ID",
        ),
        sa.Column(
            "question_msgtime",
            sa.BigInteger(),
            nullable=False,
            comment="客户问题消息时间（毫秒）",
        ),
        sa.Column("question_content", sa.Text(), nullable=True, comment="客户问题文本"),
        sa.Column(
            "reply_msgid", sa.String(length=255), nullable=True, comment="回复消息 ID"
        ),
        sa.Column(
            "reply_msgtime",
            sa.BigInteger(),
            nullable=True,
            comment="回复消息时间（毫秒）",
        ),
        sa.Column(
            "reply_duration_seconds",
            sa.Integer(),
            nullable=True,
            comment="回复时长（秒）",
        ),
        sa.Column(
            "responder_type",
            sa.SmallInteger(),
            nullable=True,
            comment="回复人类型 1=机器人/2=员工",
        ),
        sa.Column("staff_id", sa.Integer(), nullable=True, comment="员工 ID"),
        sa.Column(
            "staff_name", sa.String(length=64), nullable=True, comment="员工姓名快照"
        ),
        sa.Column(
            "department_id", sa.Integer(), nullable=True, comment="部门 ID（冗余）"
        ),
        sa.Column("bucket", sa.String(length=16), nullable=False, comment="分桶"),
        sa.Column(
            "is_deleted",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="逻辑删除: 0=未删除, 1=已删除",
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
        sa.ForeignKeyConstraint(
            ["staff_id"],
            ["staffs.id"],
            ondelete="SET NULL",
            name="fk_chat_analysis_reply_events_staff",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            ondelete="SET NULL",
            name="fk_chat_analysis_reply_events_department",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_chat_analysis_reply_events_report_date",
        "chat_analysis_reply_events",
        ["report_date"],
    )
    op.create_index(
        "ix_chat_analysis_reply_events_staff_id",
        "chat_analysis_reply_events",
        ["staff_id"],
    )
    op.create_index(
        "ix_chat_analysis_reply_events_department_id",
        "chat_analysis_reply_events",
        ["department_id"],
    )
    op.create_index(
        "ix_chat_analysis_reply_events_customer_wx_user_id",
        "chat_analysis_reply_events",
        ["customer_wx_user_id"],
    )
    op.create_index(
        "ix_chat_analysis_reply_events_bucket", "chat_analysis_reply_events", ["bucket"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_chat_analysis_reply_events_bucket", table_name="chat_analysis_reply_events"
    )
    op.drop_index(
        "ix_chat_analysis_reply_events_customer_wx_user_id",
        table_name="chat_analysis_reply_events",
    )
    op.drop_index(
        "ix_chat_analysis_reply_events_department_id",
        table_name="chat_analysis_reply_events",
    )
    op.drop_index(
        "ix_chat_analysis_reply_events_staff_id",
        table_name="chat_analysis_reply_events",
    )
    op.drop_index(
        "ix_chat_analysis_reply_events_report_date",
        table_name="chat_analysis_reply_events",
    )
    op.drop_table("chat_analysis_reply_events")
    op.drop_index("ix_chat_analysis_reports_status", table_name="chat_analysis_reports")
    op.drop_index(
        "ix_chat_analysis_reports_report_date", table_name="chat_analysis_reports"
    )
    op.drop_table("chat_analysis_reports")
    op.drop_index("ix_staffs_name", table_name="staffs")
    op.drop_index("ix_staffs_department_id", table_name="staffs")
    op.drop_table("staffs")
    op.drop_index("ix_departments_name", table_name="departments")
    op.drop_table("departments")
