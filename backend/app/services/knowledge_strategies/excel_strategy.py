#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: excel_strategy.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: Excel(xlsx) 文件导入策略 — 按行读取, 每行一个 chunk, 固定格式: text/answer/question

import io
from typing import List

from openpyxl import load_workbook

from app.services.knowledge_strategies.base import BaseStrategy, ChunkResult


class ExcelStrategy(BaseStrategy):
    """Excel(xlsx) 文件导入策略: 每行数据作为一条知识"""

    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        读取 xlsx 内容, 首行为表头, 其余每行一个 chunk
        固定格式约定: 至少包含 text 列; 可选 question/answer 列
        :param content: 文件二进制内容
        :type content: bytes
        :param file_name: 文件名
        :type file_name: str
        :return: 分段结果列表
        :rtype: List[ChunkResult]
        """
        workbook = load_workbook(filename=io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active

        rows = sheet.iter_rows(values_only=True)
        try:
            header = next(rows)
        except StopIteration:
            return []
        header = [str(cell).strip().lower() if cell is not None else "" for cell in header]

        try:
            text_idx = header.index("text")
        except ValueError:
            return []
        question_idx = header.index("question") if "question" in header else -1
        answer_idx = header.index("answer") if "answer" in header else -1

        results: List[ChunkResult] = []
        for line_idx, row in enumerate(rows, start=2):  # 行号从 2 开始 (跳过表头)
            if row is None:
                continue
            raw_text = str(row[text_idx]).strip() if text_idx < len(row) and row[text_idx] is not None else ""
            if not raw_text:
                continue

            metadata = {}
            if question_idx >= 0 and question_idx < len(row) and row[question_idx]:
                metadata["question"] = str(row[question_idx]).strip()
            if answer_idx >= 0 and answer_idx < len(row) and row[answer_idx]:
                metadata["answer"] = str(row[answer_idx]).strip()

            results.append(
                ChunkResult(
                    text=raw_text,
                    line_number=line_idx,
                    metadata=metadata,
                )
            )
        workbook.close()
        return results
