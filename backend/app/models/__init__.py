#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: ORM 模型聚合, Alembic autogenerate 依赖本模块发现全部表
#        新增模型必须在此导入, 否则迁移会漏表

from app.models.base import Base
from app.models.chat_record import ChatRecordDay
from app.models.collection_tracker import CollectionTracker
from app.models.conversation import Conversation
from app.models.file_record import FileRecord
from app.models.knowledge import Knowledge
from app.models.registration_code import RegistrationCode, RegistrationCodeStatus
from app.models.role import Role
from app.models.user import User
from app.models.wecom_user import WecomExternalUser

__all__ = [
    "Base",
    "ChatRecordDay",
    "CollectionTracker",
    "Conversation",
    "FileRecord",
    "Knowledge",
    "RegistrationCode",
    "RegistrationCodeStatus",
    "Role",
    "User",
    "WecomExternalUser",
]
