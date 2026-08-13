#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: collection_tracker.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 采集进度追踪 — 记录哪些日期已成功采集，以及当日最大 seq（用于断点续拉）

from datetime import date

from sqlalchemy import BigInteger, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CollectionTracker(Base):
    """
    采集进度追踪

    每天一条记录，标记该天群聊消息采集进度
    last_seq 记录该天处理到的最大 seq，fetcher 取 MAX(last_seq) 作为下次拉取起点

    status 状态机：
    - partial: 当天仅采到部分（任务于当天启动时，跨日边界凌晨段已落库但白天段未采）
    - success: 完整采完（次日作为"前一天"重采后翻转，或补拉窗口内重采完成）

    :ivar collect_date: 已采集日期 (唯一)
    :ivar status: 采集状态 (success / partial)
    :ivar message_count: 该日总消息数
    :ivar last_seq: 该日处理到的最大 seq，用于断点续拉
    """

    STATUS_SUCCESS: str = "success"
    """完整采完"""
    STATUS_PARTIAL: str = "partial"
    """当天仅采到部分（次日重采或补拉窗口兜底）"""

    __tablename__ = "collection_tracker"

    collect_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, comment="已采集日期")
    status: Mapped[str] = mapped_column(
        String(32),
        default=STATUS_SUCCESS,
        nullable=False,
        comment="采集状态: success=完整采完 / partial=当天仅采到部分",
    )
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="该日总消息数")
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="该日最大 seq，用于续拉")
