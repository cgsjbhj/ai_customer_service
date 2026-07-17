#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: txt_strategy.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: TXT 文件导入策略 — 按段落分割, 每段落一个 chunk

from typing import List

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.services.knowledge_strategies.base import BaseStrategy, ChunkResult


class TxtStrategy(BaseStrategy):
    """TXT 文件导入策略: 使用 RecursiveCharacterTextSplitter 按段落分割"""

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50) -> None:
        """
        :param chunk_size: 每段最大字符数
        :param chunk_overlap: 段落重叠字符数
        """
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", ".", "!", "?", " ", ""],
            length_function=len,
        )

    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        将 TXT 内容按段落分割为 chunk
        :param content: 文件二进制内容
        :param file_name: 文件名
        :return: 分段结果列表
        """
        text = content.decode("utf-8", errors="replace")
        # 用 langchain splitter 分块
        docs = self.splitter.create_documents([text])
        results: List[ChunkResult] = []
        # 计算每个 doc 在原文中的近似行号
        lines = text.split("\n")
        char_pos = 0
        for doc in docs:
            chunk_text = doc.page_content
            # 查找此 chunk 在原文中的起始位置
            start_pos = text.find(chunk_text, char_pos)
            if start_pos < 0:
                start_pos = char_pos
            # 估算行号 (从 1 开始)
            line_num = text[: start_pos + 1].count("\n") + 1
            results.append(ChunkResult(text=chunk_text, line_number=line_num))
            char_pos = start_pos + len(chunk_text)
        return results
