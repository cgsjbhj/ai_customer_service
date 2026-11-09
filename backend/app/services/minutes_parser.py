#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: minutes_parser.py
# @Author: AI
# @Date: 2026/11/4
# @Desc: 纪要标记识别与分节解析（纯函数，无 DB）— spec: report-minutes
#        标记：#实施纪要#/#回访纪要#（行首；#与##两侧各自合法可混用、【】括号可省略、容忍##误敲为# #）；
#        分节：一、基本信息 / 二、今日(重点)工作(内容) / 三、客户问题及方案 / 四、明日计划(变体)；
#        解析失败整段原文兜底入"今日工作"，逐字摘录不改写。

import re
import unicodedata
from typing import Dict, Optional, Tuple

MINUTES_TYPE_IMPLEMENTATION = "implementation"
MINUTES_TYPE_VISIT = "visit"

# 标记（行首；两侧各自 #/##/# #（# 间空白）变体、【】括号可省略；NFKC 归一后匹配）
_MARKER_RE = re.compile(r"^【?(?:#[ \t]*#?)(实施纪要|回访纪要)(?:#[ \t]*#?)】?")

# 分节标题（行首；宽容"今日工作/今日重点工作内容"、"明日计划/需要提前安排事项"等变体）
_SECTION_BASE_INFO = re.compile(r"^一[、.．]\s*基本信息")
_SECTION_TODAY_WORK = re.compile(r"^二[、.．]\s*今日(重点)?工作(内容)?")
_SECTION_ISSUES = re.compile(r"^三[、.．]\s*客户问题及方案")
_SECTION_TOMORROW = re.compile(r"^四[、.．]\s*明日计划(/需要提前安排事项)?")

SECTION_KEYS = ("base_info", "today_work", "issues", "tomorrow_plan")


def detect_minutes(content: str) -> Optional[Tuple[str, str]]:
    """
    识别纪要标记：正文 NFKC 归一、去首尾空白后行首即标记才算纪要。
    标准形态 #实施纪要#/#回访纪要#，#与##两侧各自合法（可混用）、外层【】括号可省略、容忍##误敲为# #。

    :param content: 消息正文原文
    :type content: str
    :return: (纪要类型, 剥离标记后的正文)；非纪要消息返回 None
    :rtype: Optional[Tuple[str, str]]
    """
    if not content:
        return None
    normalized = unicodedata.normalize("NFKC", content).strip()
    match = _MARKER_RE.match(normalized)
    if match is None:
        return None
    minutes_type = MINUTES_TYPE_IMPLEMENTATION if match.group(1) == "实施纪要" else MINUTES_TYPE_VISIT
    body = normalized[match.end() :].strip()
    return minutes_type, body


def split_sections(body: str) -> Dict[str, str]:
    """
    将纪要正文按节标题切分为四段文本（逐字摘录）。

    缺失的节为空串；一个节标题都匹配不到时整段原文兜底落入"今日工作"（不丢条目）。

    :param body: 剥离标记后的纪要正文
    :type body: str
    :return: {"base_info", "today_work", "issues", "tomorrow_plan"}
    :rtype: Dict[str, str]
    """
    sections: Dict[str, str] = dict.fromkeys(SECTION_KEYS, "")
    if not body:
        return sections
    current: Optional[str] = None
    buffers: Dict[str, list] = {key: [] for key in SECTION_KEYS}
    for line in body.splitlines():
        stripped = line.strip()
        if _SECTION_BASE_INFO.match(stripped):
            current = "base_info"
            continue
        if _SECTION_TODAY_WORK.match(stripped):
            current = "today_work"
            continue
        if _SECTION_ISSUES.match(stripped):
            current = "issues"
            continue
        if _SECTION_TOMORROW.match(stripped):
            current = "tomorrow_plan"
            continue
        if current is not None:
            buffers[current].append(line.rstrip())
    if all(not buffers[key] for key in SECTION_KEYS):
        # 无任何可识别节标题：整段原文兜底（spec: 解析失败不丢条目）
        sections["today_work"] = body.strip()
        return sections
    for key in SECTION_KEYS:
        sections[key] = "\n".join(buffers[key]).strip()
    return sections
