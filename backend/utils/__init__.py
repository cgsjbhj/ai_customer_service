#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 后端公用工具包 (无业务关联, 可供消费者/定时任务等独立模块引入)

from utils.producer import (
    AbstractMessageProducer,
    RedisStreamProducer,
    TaskPayload,
    create_producer,
)

__all__ = [
    "AbstractMessageProducer",
    "RedisStreamProducer",
    "TaskPayload",
    "create_producer",
]
