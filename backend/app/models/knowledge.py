#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: knowledge.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 知识库 ORM 模型 — 存储分段后的知识记录 (元数据 + 原始文本)
from typing import Optional

from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Knowledge(Base):
    """
    知识库记录 — 一条知识对应一个分段 chunk

    :ivar file_record_id: 关联 file_records 表 id (历史数据为 NULL, 可空)
    """

    __tablename__ = "knowledges"

    # ---- 文件溯源 ----
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="源文件名")
    line_number: Mapped[int] = mapped_column(Integer, default=0, comment="文件行号 (txt段落序号/csv-excel行号)")
    file_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("file_records.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="关联 file_records 表 id",
    )

    # ---- 上传 & 归属 ----
    uploader: Mapped[str] = mapped_column(String(100), nullable=False, comment="上传人")
    upload_time: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="上传时间 (13位毫秒时间戳)")
    last_modified_time: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="最后修改时间 (13位毫秒时间戳)")
    upload_source: Mapped[int] = mapped_column(Integer, default=1, comment="上传来源 (1=文件导入, 2=手工QA)")

    # ---- 文件类型 ----
    file_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="文件类型 (txt/csv/xlsx/qa)")

    # ---- 知识库归属 ----
    knowledge_base_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False, comment="知识库 id")

    # ---- 内容校验 ----
    content_md5: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="原始文本 MD5")

    # ---- 业务属性 ----
    business_module: Mapped[str] = mapped_column(String(100), default="", comment="业务模块名")
    status: Mapped[int] = mapped_column(Integer, default=1, comment="状态: 0=禁用, 1=启用")

    # ---- 核心内容 ----
    original_text: Mapped[str] = mapped_column(Text, nullable=False, comment="原始文本 (分段后的 chunk)")
    answer: Mapped[str] = mapped_column(Text, default="", comment="预留 answer 字段")
    question: Mapped[str] = mapped_column(Text, default="", comment="预留 question 字段")

    # ---- 统计 & 标记 ----
    content_size: Mapped[int] = mapped_column(Integer, default=0, comment="内容大小 (字符数)")
    recall_count: Mapped[int] = mapped_column(Integer, default=0, comment="召回次数")
    hotness: Mapped[int] = mapped_column(Integer, default=0, comment="热度标记 0-9")

    def __repr__(self) -> str:
        return f"<Knowledge(id={self.id}, file={self.file_name}, status={self.status})>"
