#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: base.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: 文件导入策略基类 — 定义加载 + 分段接口

from abc import ABC, abstractmethod
from typing import Dict, List


class ChunkResult:
    """分段结果: 包含 Document 及其溯源信息"""

    def __init__(self, text: str, line_number: int = 0, metadata: Dict = None) -> None:
        self.text = text
        self.line_number = line_number
        self.metadata = metadata or {}

    def __repr__(self) -> str:
        return f"<ChunkResult(line={self.line_number}, text_len={len(self.text)})>"


class BaseStrategy(ABC):
    """文件导入策略基类"""

    @abstractmethod
    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        加载并分段文件内容
        :param content: 文件二进制内容
        :type content: bytes
        :param file_name: 源文件名
        :type file_name: str
        :return: 分段结果列表
        :rtype: List[ChunkResult]
        """
        ...
