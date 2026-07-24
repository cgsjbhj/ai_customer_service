#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: txt_strategy.py
# @Author: 金松
# @Date: 2026/7/14
# @Desc: TXT 文件导入策略 — FAQ 结构感知切分 (问题:/答案: 配对), 非 FAQ 回退 RecursiveCharacterTextSplitter

from typing import List

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.services.knowledge_strategies.base import BaseStrategy, ChunkResult

# FAQ 前缀 (严格半角冒号, 不兼容全角 / 问： / 答： 等变体)
QUESTION_PREFIX = "问题:"
ANSWER_PREFIX = "答案:"

# 回退字符切分 / 二级切分的默认参数
_DEFAULT_CHUNK_SIZE = 500
_DEFAULT_CHUNK_OVERLAP = 50
_DEFAULT_MAX_ANSWER_CHARS = 1500


class TxtStrategy(BaseStrategy):
    """TXT 文件导入策略: FAQ 结构感知切分优先, 非 FAQ 回退 RecursiveCharacterTextSplitter"""

    def __init__(
        self,
        chunk_size: int = _DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = _DEFAULT_CHUNK_OVERLAP,
        max_answer_chars: int = _DEFAULT_MAX_ANSWER_CHARS,
    ) -> None:
        """
        :param chunk_size: 回退/二级切分时每段最大字符数
        :type chunk_size: int
        :param chunk_overlap: 回退/二级切分时段落重叠字符数
        :type chunk_overlap: int
        :param max_answer_chars: 单条答案超过该阈值则对答案做二级切分, question 完整保留
        :type max_answer_chars: int
        """
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", ".", "!", "?", " ", ""],
            length_function=len,
        )
        self.max_answer_chars = max_answer_chars

    def load_and_split(self, content: bytes, file_name: str) -> List[ChunkResult]:
        """
        将 TXT 内容分段: FAQ 结构感知优先, 否则回退字符切分
        :param content: 文件二进制内容
        :type content: bytes
        :param file_name: 源文件名
        :type file_name: str
        :return: 分段结果列表; 空文件或无有效 FAQ 配对时返回空列表
        :rtype: List[ChunkResult]
        """
        text = content.decode("utf-8", errors="replace")
        if not text.strip():
            return []

        lines = text.splitlines()
        if self._is_faq(lines):
            return self._parse_faq(lines)
        return self._fallback_split(text)

    def _is_faq(self, lines: List[str]) -> bool:
        """
        判定是否为 FAQ 结构: 出现 问题: 或 答案: 任一标记即视为 FAQ 模式
        无效配对 (有问无答/有答无问) 由 _parse_faq 过滤为空, 不影响回退判定
        :param lines: 文本行列表
        :type lines: List[str]
        :return: 是否进入 FAQ 解析
        :rtype: bool
        """
        for line in lines:
            stripped = line.lstrip()
            if stripped.startswith(QUESTION_PREFIX) or stripped.startswith(ANSWER_PREFIX):
                return True
        return False

    def _parse_faq(self, lines: List[str]) -> List[ChunkResult]:
        """
        行级状态机解析 FAQ 配对
        - 遇 问题: 收割上一配对, 开新 question 并记录 1-based 行号
        - 遇 答案: 切换到 answer 缓冲
        - 其他行 (游离行) 归入当前活跃缓冲: 已进入 answer 则进 answer, 否则进 question
        :param lines: 文本行列表
        :type lines: List[str]
        :return: 分段结果列表
        :rtype: List[ChunkResult]
        """
        results: List[ChunkResult] = []
        question_lines: List[str] = []
        answer_lines: List[str] = []
        in_answer = False
        question_line_number = 0

        def _flush() -> None:
            """收割当前积累的 question/answer 配对"""
            nonlocal question_lines, answer_lines
            if question_lines:
                question = "\n".join(question_lines).strip()
                answer = "\n".join(answer_lines).strip()
                results.extend(
                    self._split_long_answer(
                        question=question,
                        answer=answer,
                        line_number=question_line_number,
                    )
                )
            question_lines = []
            answer_lines = []

        for idx, raw_line in enumerate(lines, start=1):
            stripped = raw_line.lstrip()
            if stripped.startswith(QUESTION_PREFIX):
                _flush()
                first = stripped[len(QUESTION_PREFIX) :].strip()
                question_lines = [first] if first else []
                answer_lines = []
                in_answer = False
                question_line_number = idx
            elif stripped.startswith(ANSWER_PREFIX):
                in_answer = True
                part = stripped[len(ANSWER_PREFIX) :].strip()
                if part:
                    answer_lines.append(part)
            elif question_lines:
                # 游离行归入当前活跃缓冲
                if in_answer:
                    answer_lines.append(raw_line.strip())
                else:
                    question_lines.append(raw_line.strip())

        _flush()
        return results

    def _split_long_answer(
        self,
        question: str,
        answer: str,
        line_number: int,
    ) -> List[ChunkResult]:
        """
        对超长 answer 二级切分, 否则返回单个 chunk; 无问或无答返回空
        :param question: 问题文本 (二级切分时完整保留到每个子段)
        :type question: str
        :param answer: 答案文本
        :type answer: str
        :param line_number: 问题所在行号 (子段共享)
        :type line_number: int
        :return: 分段结果列表
        :rtype: List[ChunkResult]
        """
        if not question or not answer:
            return []

        if len(answer) <= self.max_answer_chars:
            return [self._build_chunk(question, answer, line_number)]

        # 二级切分: 仅切 answer, question 完整保留
        chunks: List[ChunkResult] = []
        for doc in self.splitter.create_documents([answer]):
            sub_answer = doc.page_content.strip()
            if sub_answer:
                chunks.append(self._build_chunk(question, sub_answer, line_number))
        return chunks

    @staticmethod
    def _build_chunk(question: str, answer: str, line_number: int) -> ChunkResult:
        """
        构造单个 FAQ chunk: text 为 question+answer 拼接, metadata 含 question/answer
        :param question: 问题文本
        :type question: str
        :param answer: 答案文本
        :type answer: str
        :param line_number: 行号
        :type line_number: int
        :return: 分段结果
        :rtype: ChunkResult
        """
        return ChunkResult(
            text=f"{question}\n{answer}",
            line_number=line_number,
            metadata={"question": question, "answer": answer},
        )

    def _fallback_split(self, text: str) -> List[ChunkResult]:
        """
        非 FAQ 回退: RecursiveCharacterTextSplitter 字符切分, 不提取 question/answer
        :param text: 完整文本
        :type text: str
        :return: 分段结果列表
        :rtype: List[ChunkResult]
        """
        docs = self.splitter.create_documents([text])
        results: List[ChunkResult] = []
        char_pos = 0
        for doc in docs:
            chunk_text = doc.page_content
            start_pos = text.find(chunk_text, char_pos)
            if start_pos < 0:
                start_pos = char_pos
            line_num = text[: start_pos + 1].count("\n") + 1
            results.append(ChunkResult(text=chunk_text, line_number=line_num))
            char_pos = start_pos + len(chunk_text)
        return results
