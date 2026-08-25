#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: file_record.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产 ORM 模型 — 记录上传至 COS 的文件资产元数据 (含去重/引用计数/清理标记)
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FileRecord(Base):
    """
    文件资产模型 — 每个被上传的文件资产一行记录

    :ivar id: 主键 (继承自 Base)
    :ivar uploader: 上传人
    :ivar file_name: 原始文件名
    :ivar file_size_kb: 文件大小 (整数, 单位 KB)
    :ivar file_md5: 文件级 MD5 (内容寻址去重键, 普通索引, 不加唯一约束)
    :ivar ref_count: 活跃引用数 (关联未逻辑删除的 Knowledge 行数, CHECK 约束禁止为负)
    :ivar file_key: COS 对象 Key
    :ivar download_url: COS 访问地址
    :ivar upload_source: 上传来源枚举 (1=知识库导入, 2=聊天图片采集, 3=报告分享HTML)
    :ivar upload_status: 上传状态枚举 (1=未上传/2=上传中/3=已上传)
    :ivar file_type: 文件类型 (如 txt/csv/xlsx)
    :ivar business_module: 业务模块名
    :ivar pending_delete_at: 待清理标记时间 (COS 删除失败置位, 等待 scheduler 重试, 可空)
    :ivar is_deleted: 逻辑删除 (继承自 Base)
    :ivar created_at: 创建时间 (继承自 Base)
    :ivar updated_at: 更新时间 (继承自 Base)
    """

    __tablename__ = "file_records"
    __table_args__ = (CheckConstraint("ref_count >= 0", name="ck_file_records_ref_count_non_negative"),)

    uploader: Mapped[str] = mapped_column(String(100), nullable=False, comment="上传人")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    file_size_kb: Mapped[int] = mapped_column(Integer, nullable=False, comment="文件大小 (KB)")
    file_md5: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="文件级 MD5 (内容寻址去重键, 非唯一)",
    )
    ref_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="活跃引用数 (关联未逻辑删除的 Knowledge 行数)",
    )
    file_key: Mapped[str] = mapped_column(String(255), nullable=False, comment="COS 对象 Key")
    download_url: Mapped[str] = mapped_column(String(512), nullable=False, comment="COS 访问地址")
    upload_source: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="上传来源: 1=知识库导入, 2=聊天图片采集, 3=报告分享HTML",
    )
    upload_status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        comment="上传状态: 1=未上传/2=上传中/3=已上传",
    )
    file_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="文件类型 (如 txt/csv/xlsx)")
    business_module: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="业务模块名")
    pending_delete_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="待清理标记时间 (COS 删除失败置位, 等待 scheduler 重试)",
    )

    def __repr__(self) -> str:
        return f"<FileRecord id={self.id} file={self.file_name!r} ref_count={self.ref_count}>"
