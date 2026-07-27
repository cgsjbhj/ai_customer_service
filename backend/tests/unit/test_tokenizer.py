#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_tokenizer.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: tokenizer 单元测试

from app.services.tokenizer import tokenize


class TestTokenizer:
    """tokenize 函数单元测试"""

    def test_chinese_business_terms(self) -> None:
        """中文业务术语: "采购入库单据" 应含 "采购"/"入库"/"单据" 等复合词"""
        result = tokenize("采购入库单据")
        # 不断言精确切分结果, 断言关键业务词在结果中
        assert "采购" in result
        assert "入库" in result
        assert "单据" in result

    def test_empty_string(self) -> None:
        """空串应返回空列表"""
        assert tokenize("") == []

    def test_blank_string(self) -> None:
        """纯空白字符串应返回空列表"""
        assert tokenize("   ") == []

    def test_english_only(self) -> None:
        """纯英文文本, 如 "hello world", 应含 "hello"/"world" (单字母介词/冠词被过滤)"""
        result = tokenize("hello world")
        assert "hello" in result
        assert "world" in result

    def test_punctuation_filtered(self) -> None:
        """含标点的句子, 标点应被过滤, 仅保留有意义词汇"""
        result = tokenize("冲账，怎么操作？")
        # 标点不应出现在结果中
        assert all(len(w) > 1 for w in result)  # 无单字符 (含标点已被过滤)
        assert "冲账" in result
        assert "操作" in result

    def test_single_char_filtered(self) -> None:
        """含 "的"/"在"/"了" 等单字的句子, 结果不应包含单字"""
        result = tokenize("我在处理退货的申请了")
        # 单字不应出现
        assert "的" not in result
        assert "在" not in result
        assert "了" not in result
        # 有意义的双字及以上词应保留
        assert "处理" in result
        assert "退货" in result
        assert "申请" in result

    def test_mixed_chinese_english(self) -> None:
        """中英混合文本"""
        result = tokenize("Apple 采购入库单据")
        assert "采购" in result
        assert "入库" in result
        assert "单据" in result
        assert "Apple" in result

    def test_all_single_chars(self) -> None:
        """全部是单字的句子应返回空列表"""
        result = tokenize("的了在把")
        assert result == []

    def test_leading_trailing_whitespace(self) -> None:
        """带前后空白的文本"""
        result = tokenize("  采购入库  ")
        assert "采购" in result
        assert "入库" in result
