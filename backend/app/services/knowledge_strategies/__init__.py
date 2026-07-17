#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: __init__.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 文件导入策略注册与工厂

from typing import List

from app.services.knowledge_strategies.base import BaseStrategy
from app.services.knowledge_strategies.csv_strategy import CsvStrategy
from app.services.knowledge_strategies.excel_strategy import ExcelStrategy
from app.services.knowledge_strategies.txt_strategy import TxtStrategy


def get_strategy(file_type: str) -> BaseStrategy:
    """
    根据文件类型获取对应的导入策略
    :param file_type: 文件类型 (txt/csv/xlsx)
    :type file_type: str
    :return: 策略实例
    :rtype: BaseStrategy
    :raises ValueError: 不支持的文件类型
    """
    strategies = {
        "txt": TxtStrategy(),
        "csv": CsvStrategy(),
        "xlsx": ExcelStrategy(),
    }
    strategy = strategies.get(file_type.lower())
    if strategy is None:
        raise ValueError(f"不支持的文件类型: {file_type}, 仅支持 txt/csv/xlsx")
    return strategy


def supported_file_types() -> List[str]:
    """
    返回支持的文件类型列表
    :return: 文件类型列表
    :rtype: List[str]
    """
    return ["txt", "csv", "xlsx"]
