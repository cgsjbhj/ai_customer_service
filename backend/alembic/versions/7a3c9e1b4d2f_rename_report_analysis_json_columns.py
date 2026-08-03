"""rename chat analysis report json columns

将 chat_analysis_reports 上三个分析维度 JSON 列改名/重构，使 schema 与模型对齐：
  topics_json      -> demand_analysis_json   （诉求内容分析，含主题）
  compliments_json -> sentiment_analysis_json（客户情绪分析，含表扬/批评）
  unresolved_json  -> product_issues_json    （产品/活动问题）

Revision ID: 7a3c9e1b4d2f
Revises: 06a7b8c9d0e1
Create Date: 2026-08-03

"""

from alembic import op
import sqlalchemy as sa

revision = "7a3c9e1b4d2f"
down_revision = "06a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 先加新的三个分析维度列（均 nullable，历史报告保持 NULL，下次生成时回填）
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "demand_analysis_json",
            sa.JSON(),
            nullable=True,
            comment="诉求内容分析（咨询/反馈/投诉/建议/成交 + 主题）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "sentiment_analysis_json",
            sa.JSON(),
            nullable=True,
            comment="客户情绪分析（正/中/负 + 烈度 + 表扬批评）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "product_issues_json",
            sa.JSON(),
            nullable=True,
            comment="产品/活动问题（痛点/bug/文案歧义）",
        ),
    )
    # 再删除被替代的旧列（结构已变更，旧数据不再被代码读取）
    op.drop_column("chat_analysis_reports", "topics_json")
    op.drop_column("chat_analysis_reports", "compliments_json")
    op.drop_column("chat_analysis_reports", "unresolved_json")


def downgrade() -> None:
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "topics_json",
            sa.JSON(),
            nullable=True,
            comment="主题分布",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "compliments_json",
            sa.JSON(),
            nullable=True,
            comment="表扬/批评分析",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "unresolved_json",
            sa.JSON(),
            nullable=True,
            comment="未解决问题转需求",
        ),
    )
    op.drop_column("chat_analysis_reports", "demand_analysis_json")
    op.drop_column("chat_analysis_reports", "sentiment_analysis_json")
    op.drop_column("chat_analysis_reports", "product_issues_json")
