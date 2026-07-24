#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: csv_strategy.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: CSV 文件导入策略 — 按行读取, 每行一个 chunk, 固定格式: text/answer/question

import csv
import io
from typing import List

from app.services.knowledge_strategies.base import BaseStrategy, ChunkResult


class CsvStrategy(BaseStrategy):
    """CSV 文件导入策略: 每行数据作为一条知识"""

    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        读取 CSV 内容, 每行一个 chunk
        固定格式约定: 至少包含 text 列; 可选 question/answer 列
        :param content: 文件二进制内容
        :param file_name: 文件名
        :return: 分段结果列表
        """
        text = content.decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))

        results: List[ChunkResult] = []
        for line_idx, row in enumerate(reader, start=2):  # 行号从 2 开始 (跳过表头)
            raw_text = (row.get("text") or "").strip()
            if not raw_text:
                continue

            metadata = {}
            if "question" in row and row["question"].strip():
                metadata["question"] = row["question"].strip()
            if "answer" in row and row["answer"].strip():
                metadata["answer"] = row["answer"].strip()

            results.append(
                ChunkResult(
                    text=raw_text,
                    line_number=line_idx,
                    metadata=metadata,
                )
            )
        return results
