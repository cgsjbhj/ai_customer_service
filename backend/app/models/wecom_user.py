#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_user.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户主数据 ORM 模型 — 存储群聊采集消息中 from userid 对应的用户信息

from sqlalchemy import BigInteger, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WecomExternalUser(Base):
    """
    企微外部用户主数据

    存储群聊采集消息中 from userid 对应的用户信息（名称/类型/群/租户/加入时间）。
    以 wx_user_id 为业务唯一键（建唯一索引），一行一用户。

    :ivar wx_user_id: 企微用户 ID（业务唯一键，唯一索引）
    :ivar user_type: 用户类型整数枚举（1=机器人，2=员工，3=客户，4=未知人员）
    :ivar group_name: 所在群名称
    :ivar name: 用户名称
    :ivar group_id: 租户 ID，默认 0（独立租户编号，与企微 roomid 解耦，运营手动维护）
    :ivar join_time: 加入时间（13 位毫秒时间戳，来自群详情 join_time 秒级转毫秒）
    """

    __tablename__ = "wecom_external_users"

    wx_user_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, comment="企微用户 ID（唯一）")
    user_type: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="用户类型: 1=机器人, 2=员工, 3=客户, 4=未知"
    )
    group_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="所在群名称")
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="用户名称")
    group_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="租户 ID（运营手动维护，默认 0）")
    join_time: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, comment="加入时间（13 位毫秒时间戳）")

    def __repr__(self) -> str:
        return (
            f"<WecomExternalUser(id={self.id}, wx_user_id={self.wx_user_id}, "
            f"user_type={self.user_type}, name={self.name})>"
        )
