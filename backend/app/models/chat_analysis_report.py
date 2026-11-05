#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_report.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 ORM 模型 — 报告头(chat_analysis_reports) + 配对事件流水(chat_analysis_reply_events)

from datetime import date, datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ChatAnalysisReport(Base):
    """
    聊天分析报告头 — 每天/全局一行

    存储跨群日报的状态机、源指纹、扫描窗口与六类结构化 JSON 字段。

    :ivar report_date: 报告日期（唯一）
    :ivar status: 状态 pending/generating/succeeded/failed/stale
    :ivar source_fingerprint: 源消息 SHA-256 指纹（用于幂等）
    :ivar scan_window_start: 扫描下界（前一日 00:00:00 CST）
    :ivar scan_window_end: 扫描上界（前一日 23:59:59 CST）
    :ivar overview_json: 一览图 KPI
    :ivar staff_snapshot_json: 员工时效分布（按部门分组）
    :ivar group_reply_stats_json: 员工群回复统计（全群口径，不区分绑定关系）
    :ivar customer_volume_json: 客户咨询量 TOP N
    :ivar demand_analysis_json: 诉求内容分析（2026-09 恢复，与需求清单并存；原始结构，分组查询时计算）
    :ivar requirement_analysis_json: 需求分析清单（LLM 提炼可排期需求，按部门组归类）
    :ivar sentiment_analysis_json: 已停用（2026-08），列保留历史数据，代码不再读写
    :ivar product_issues_json: 产品/活动问题（痛点/bug/文案歧义）
    :ivar model_name: 实际模型名
    :ivar prompt_version: 提示词版本
    :ivar retry_count: 当前指纹失败次数
    :ivar last_error: 安全失败原因
    :ivar generated_at: 生成完成时间
    """

    __tablename__ = "chat_analysis_reports"
    __table_args__ = (UniqueConstraint("report_date", "time_slot", name="uq_chat_analysis_reports_date_slot"),)

    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="报告日期")
    time_slot: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="day",
        comment="时段 day(09:00-18:30) / evening(18:30-24:00) / night(00:00-09:00)",
    )
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, index=True, comment="报告状态")
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, comment="源消息 SHA-256 指纹")
    scan_window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="扫描下界")
    scan_window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="扫描上界")
    overview_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True, comment="一览图 KPI")
    staff_snapshot_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="员工时效分布（按部门分组）"
    )
    group_reply_stats_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
        comment="员工群回复统计（全群口径：回复量(群)/发送消息总数）",
    )
    customer_volume_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="客户咨询量 TOP N"
    )
    unbound_rooms_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
        comment="绑定覆盖率治理：未绑定活跃群清单（报告期有消息但无绑定的群）",
    )
    demand_analysis_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="诉求内容分析（2026-09 恢复，与需求清单并存；原始结构，分组查询时计算）"
    )
    requirement_analysis_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="需求分析清单（LLM 提炼可排期需求，按部门组归类，P1-P3 优先级）"
    )
    sentiment_analysis_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="已停用（2026-08），列保留历史数据，代码不再读写"
    )
    product_issues_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="产品/活动问题（痛点/bug/文案歧义）"
    )
    behavior_analysis_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="行为数据分析（发言时段/活跃分层/@客服，算法算）"
    )
    service_quality_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="服务效果分析（解决率/闭环/话术短板）"
    )
    risk_analysis_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="已停用（2026-08），列保留历史数据，代码不再读写"
    )
    customer_segmentation_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="已停用（2026-08），列保留历史数据，代码不再读写"
    )
    intent_classification_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="客户消息意图分类结果（收尾话术过滤用）"
    )
    minutes_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
        comment="实施/回访纪要（按实施组分块的条目+五段点评+零提交统计，day 槽承载；spec: report-minutes）",
    )
    report_markdown: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="报告 Markdown 全文（供下载）")
    model_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="实际模型名")
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1", comment="提示词版本")
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="当前指纹失败次数")
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="安全失败原因")
    generated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="生成完成时间"
    )

    def __repr__(self) -> str:
        return f"<ChatAnalysisReport(id={self.id}, report_date={self.report_date}, status={self.status})>"


class ChatAnalysisReplyEvent(Base):
    """
    配对事件流水 — 每条「客户问 → 员工答」回合一行

    所有时效类 KPI 由本表 SQL 聚合得到。冗余 staff_name/department_id/customer_name/room_name
    作为生成时刻快照，员工改名/换部门不影响历史报告。

    :ivar report_date: 关联报告日期
    :ivar roomid: 群 ID
    :ivar room_name: 群名快照
    :ivar customer_wx_user_id: 客户企微 userid
    :ivar customer_name: 客户名快照
    :ivar question_msgid: 客户问题消息 ID
    :ivar question_msgtime: 客户问题消息时间（毫秒）
    :ivar question_content: 客户问题文本
    :ivar reply_msgid: 回复消息 ID（未回复时为 None）
    :ivar reply_msgtime: 回复消息时间（毫秒）
    :ivar reply_duration_seconds: 回复时长（秒）；未回复为 None
    :ivar responder_type: 回复人类型 1=机器人/2=员工/None=未回复
    :ivar staff_id: 员工 ID（仅当 responder_type=2 且命中员工表）
    :ivar staff_name: 员工姓名快照
    :ivar department_id: 部门 ID（冗余，便于 SQL 聚合）
    :ivar bucket: 分桶 under_1/1_5/5_15/15_30/over_30/unanswered
    """

    __tablename__ = "chat_analysis_reply_events"

    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="报告日期")
    time_slot: Mapped[str] = mapped_column(String(16), nullable=False, default="day", comment="时段 day/evening/night")
    roomid: Mapped[str] = mapped_column(String(255), nullable=False, comment="群 ID")
    room_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="群名快照")
    customer_wx_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="客户企微 userid")
    customer_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="客户名快照")
    question_msgid: Mapped[str] = mapped_column(String(255), nullable=False, comment="客户问题消息 ID")
    question_msgtime: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="客户问题消息时间（毫秒）")
    question_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="客户问题文本")
    reply_msgid: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="回复消息 ID")
    reply_msgtime: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, comment="回复消息时间（毫秒）")
    reply_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="回复时长（秒）")
    responder_type: Mapped[Optional[int]] = mapped_column(
        SmallInteger, nullable=True, comment="回复人类型 1=机器人/2=员工"
    )
    staff_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("staffs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="员工 ID",
    )
    staff_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="员工姓名快照")
    responder_wx_user_id: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="人工回复人企微 userid（未匹配员工时用于治理）",
    )
    department_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="部门 ID（冗余）",
    )
    bucket: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="分桶")
    responsibility_mode: Mapped[Optional[str]] = mapped_column(
        String(16),
        nullable=True,
        index=True,
        comment="负责模式快照 exclusive/shared",
    )
    assignment_time_slot: Mapped[Optional[str]] = mapped_column(
        String(16),
        nullable=True,
        comment="命中值班时段快照 day/evening/night/all",
    )
    is_timeout: Mapped[Optional[bool]] = mapped_column(
        Boolean,
        nullable=True,
        index=True,
        comment="是否超时（基于单一阈值；新评价唯一口径）",
    )
    assigned_staff_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("staffs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="指派负责人员工 ID 快照（独占群单人时回填，未回复归个人用）",
    )

    def __repr__(self) -> str:
        return f"<ChatAnalysisReplyEvent(id={self.id}, report_date={self.report_date}, bucket={self.bucket})>"
