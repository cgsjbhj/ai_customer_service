#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: 适配器注册与工厂 — send_source 映射到具体适配器类
from typing import Dict, Optional, Type

from app.adapters.base import BaseAdapter

_registry: Dict[int, Type[BaseAdapter]] = {}


def register_adapter(send_source: int, adapter_cls: Type[BaseAdapter]) -> None:
    """
    注册 send_source → 适配器类映射
    :param send_source: 发送源标识 (1=有机云)
    :type send_source: int
    :param adapter_cls: 适配器类 (非实例)
    :type adapter_cls: Type[BaseAdapter]
    :return: None
    :rtype: None
    """
    _registry[send_source] = adapter_cls


def get_adapter_class(send_source: int) -> Optional[Type[BaseAdapter]]:
    """
    获取 send_source 对应的适配器类
    :param send_source: 发送源标识
    :type send_source: int
    :return: 适配器类，未注册时返回 None
    :rtype: Optional[Type[BaseAdapter]]
    """
    return _registry.get(send_source)
