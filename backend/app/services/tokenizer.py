#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: tokenizer.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: jieba 分词器, 供 PG 关键词检索对用户 query 分词

from typing import List

import jieba

# 模块级预热: 避免首请求时 jieba 加载词典 ~150ms 卡顿
jieba.initialize()


def tokenize(text: str) -> List[str]:
    """jieba 精确模式分词, 过滤空白与单字 (单字噪声大).

    供 PG 关键词检索的 query 分词。

    :param text: 待分词的原始文本
    :type text: str
    :return: 分词结果列表, 不含空白和单字
    :rtype: List[str]
    """
    if not text or not text.strip():
        return []

    words: List[str] = []
    for w in jieba.cut(text, cut_all=False):
        stripped = w.strip()
        if stripped and len(stripped) > 1:
            words.append(stripped)
    return words
