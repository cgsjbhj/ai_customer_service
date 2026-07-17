#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: excel_strategy.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: Excel 文件导入策略 — 按行读取, 每行一个 chunk, 固定格式: text/answer/question

import io
from typing import List

import openpyxl

from app.services.knowledge_strategies.base import BaseStrategy, ChunkResult


class ExcelStrategy(BaseStrategy):
    """Excel 文件导入策略: 读取第一个 sheet, 每行数据作为一条知识"""

    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        读取 Excel 内容, 每行一个 chunk
        固定格式约定: 第一行为表头, 至少包含 text 列; 可选 question/answer 列
        :param content: 文件二进制内容
        :param file_name: 文件名
        :return: 分段结果列表
        """
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            return []

        rows_iter = ws.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if header is None:
            return []

        # 构建列名→列索引映射
        col_map = {}
        for idx, col_name in enumerate(header):
            if col_name is not None:
                col_map[str(col_name).strip().lower()] = idx

        text_col = col_map.get("text")
        question_col = col_map.get("question")
        answer_col = col_map.get("answer")

        if text_col is None:
            return []

        results: List[ChunkResult] = []
        for line_idx, row in enumerate(rows_iter, start=2):  # 行号从 2 开始 (跳过表头)
            if row is None or len(row) <= text_col:
                continue
            raw_text = str(row[text_col] or "").strip()
            if not raw_text:
                continue

            metadata = {}
            if question_col is not None and len(row) > question_col and row[question_col]:
                metadata["question"] = str(row[question_col]).strip()
            if answer_col is not None and len(row) > answer_col and row[answer_col]:
                metadata["answer"] = str(row[answer_col]).strip()

            results.append(
                ChunkResult(
                    text=raw_text,
                    line_number=line_idx,
                    metadata=metadata,
                )
            )

        wb.close()
        return results
