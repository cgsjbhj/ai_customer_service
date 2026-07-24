#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_txt_strategy.py
# @Author: 金松
# @Date: 2026/7/20
# @Desc: TxtStrategy 单元测试 — FAQ 配对/游离行/非FAQ回退/超长二级切分/空文件/CRLF/多行问题

from app.services.knowledge_strategies.txt_strategy import TxtStrategy


class TestTxtStrategyFaq:
    """TxtStrategy FAQ 结构感知切分测试"""

    def test_faq_pair_splitting(self):
        """测试 FAQ 配对切分: 多组 问题:/答案: 各成一个 chunk"""
        content = ("问题:第一个问题\n答案:第一个答案\n问题:第二个问题\n答案:第二个答案\n").encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) == 2
        assert chunks[0].metadata["question"] == "第一个问题"
        assert chunks[0].metadata["answer"] == "第一个答案"
        assert chunks[0].text == "第一个问题\n第一个答案"
        assert chunks[0].line_number == 1
        assert chunks[1].metadata["question"] == "第二个问题"
        assert chunks[1].metadata["answer"] == "第二个答案"
        assert chunks[1].line_number == 3

    def test_drift_lines_merged_into_answer(self):
        """测试答案区域游离行 (含 问:/答: 全角变体) 归入当前 answer"""
        content = (
            "问题:硬件推荐\n答案:请进入商城购买\n问：怎么这么贵？\n答：都是优惠价\n问题:下一个问题\n答案:下一个答案\n"
        ).encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) == 2
        assert chunks[0].metadata["question"] == "硬件推荐"
        answer0 = chunks[0].metadata["answer"]
        assert "请进入商城购买" in answer0
        assert "怎么这么贵" in answer0
        assert "都是优惠价" in answer0
        assert chunks[1].metadata["question"] == "下一个问题"
        # 无孤儿 chunk: 所有 chunk 都有 question
        for chunk in chunks:
            assert chunk.metadata["question"]

    def test_non_faq_fallback(self):
        """测试非 FAQ 纯文本回退 RecursiveCharacterTextSplitter, 不提取 question/answer"""
        sentence = "这是一段普通文章,用于测试回退字符切分逻辑,不包含任何FAQ标记。"
        content = (sentence * 20).encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) >= 1
        for chunk in chunks:
            assert "question" not in chunk.metadata
            assert "answer" not in chunk.metadata
            assert chunk.line_number >= 1

    def test_long_answer_secondary_split(self):
        """测试超长答案二级切分: question 完整, answer 分段, line_number 共享"""
        long_answer = "答案是详细的说明内容。" * 200  # 远超 1500 字阈值
        content = f"问题:超长问题\n答案:{long_answer}\n".encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) > 1  # 被二级切分
        for chunk in chunks:
            assert chunk.metadata["question"] == "超长问题"  # question 完整不变
            assert chunk.line_number == 1  # 共享问题行号
            assert chunk.metadata["answer"]  # 子段非空
            assert chunk.text.startswith("超长问题\n")

    def test_empty_and_invalid_pairs(self):
        """测试空文件 / 仅问题无答案 / 仅答案无问题 均返回空列表"""
        strategy = TxtStrategy()
        # 空文件
        assert strategy.load_and_split(b"", "test.txt") == []
        # 仅空白
        assert strategy.load_and_split(b"   \n  \n", "test.txt") == []
        # 仅 问题: 无 答案:
        only_question = "问题:只有问题\n".encode("utf-8")
        assert strategy.load_and_split(only_question, "test.txt") == []
        # 仅 答案: 无 问题:
        only_answer = "答案:只有答案\n".encode("utf-8")
        assert strategy.load_and_split(only_answer, "test.txt") == []

    def test_crlf_line_ending_compatible(self):
        """测试 CRLF (\\r\\n) 换行兼容: 前缀匹配与配对不受 \\r 影响"""
        content = "问题:CRLF问题\r\n答案:CRLF答案\r\n".encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) == 1
        assert chunks[0].metadata["question"] == "CRLF问题"
        assert chunks[0].metadata["answer"] == "CRLF答案"
        assert chunks[0].line_number == 1

    def test_question_multiline_and_indent(self):
        """测试问题多行续行与行首缩进容错"""
        content = ("  问题:缩进的问题第一行\n续行内容\n答案:答案内容\n").encode("utf-8")
        chunks = TxtStrategy().load_and_split(content, "test.txt")

        assert len(chunks) == 1
        assert chunks[0].metadata["question"] == "缩进的问题第一行\n续行内容"
        assert chunks[0].metadata["answer"] == "答案内容"
        assert chunks[0].line_number == 1
