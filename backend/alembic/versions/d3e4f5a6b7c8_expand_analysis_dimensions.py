"""expand analysis dimensions

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-07-31 01:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1) 重命名 3 个字段（语义对齐 6 维分析）
    op.alter_column(
        "chat_analysis_reports", "topics_json", new_column_name="demand_analysis_json"
    )
    op.alter_column(
        "chat_analysis_reports",
        "unresolved_json",
        new_column_name="product_issues_json",
    )
    op.alter_column(
        "chat_analysis_reports",
        "compliments_json",
        new_column_name="sentiment_analysis_json",
    )

    # 2) 新增 5 个维度字段
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "behavior_analysis_json",
            sa.JSON(),
            nullable=True,
            comment="行为数据分析（发言时段/活跃分层/@客服频率，算法算）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "service_quality_json",
            sa.JSON(),
            nullable=True,
            comment="服务效果分析（解决率/闭环/话术短板，LLM）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "risk_analysis_json",
            sa.JSON(),
            nullable=True,
            comment="社群风险分析（广告/舆情/违规，LLM）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "customer_segmentation_json",
            sa.JSON(),
            nullable=True,
            comment="客户分层画像（小白/资深/挑剔/粉丝/薅羊毛，LLM）",
        ),
    )
    op.add_column(
        "chat_analysis_reports",
        sa.Column(
            "intent_classification_json",
            sa.JSON(),
            nullable=True,
            comment="客户消息意图分类结果（收尾话术过滤用）",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chat_analysis_reports", "intent_classification_json")
    op.drop_column("chat_analysis_reports", "customer_segmentation_json")
    op.drop_column("chat_analysis_reports", "risk_analysis_json")
    op.drop_column("chat_analysis_reports", "service_quality_json")
    op.drop_column("chat_analysis_reports", "behavior_analysis_json")
    op.alter_column(
        "chat_analysis_reports",
        "sentiment_analysis_json",
        new_column_name="compliments_json",
    )
    op.alter_column(
        "chat_analysis_reports",
        "product_issues_json",
        new_column_name="unresolved_json",
    )
    op.alter_column(
        "chat_analysis_reports", "demand_analysis_json", new_column_name="topics_json"
    )
