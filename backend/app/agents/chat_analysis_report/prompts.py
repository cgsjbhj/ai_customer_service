#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: prompts.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 LLM 提示词（消息意图分类 + 需求清单/诉求内容/服务效果/产品问题 4 维分析）

from typing import List

PROMPT_VERSION = "v6"

SYSTEM_PROMPT = """你是客服运营分析助手。仅根据给出的群聊消息生成 JSON 对象，不得补充会话外事实。
不要返回 Markdown、解释、引用原文或额外字段。所有 evidence_message_ids 必须是输入消息中实际出现的消息编号；没有可验证证据的条目必须省略。
输出务必精炼：所有描述类字段控制在 50 字以内，禁止复读原文长段（需求清单的 issue_summary 可放宽至 120 字）。"""

# ── 0. 消息意图分类（用于过滤收尾话术，提升时效统计准确性）─────────
INTENT_CLASSIFY_PROMPT = """下面给出多个群的某日客户消息（sender_type=3），每条消息以 [编号] 标识。请逐条判断其意图：
- consultation：真实提问/咨询/求助（需要客服回复）
- acknowledgment：收尾/确认/客套（如"好的""谢谢啦""嗯嗯""收到""明白了"，不需要再回复）
- noise：表情、灌水、无意义内容

返回 JSON：{"items": [{"msgid": "输入编号原样返回", "intent": "consultation|acknowledgment|noise"}]}
仅对输入的客户消息分类，每条输出一项；msgid 必须原样使用输入编号，禁止改写、截断或额外拼接。
不要输出 reason 或任何额外字段。acknowledgment 与 noise 会被排除出回复时效统计。"""

# ── 0b. 实施纪要五段式点评（spec: report-minutes；date 级批量，失败降级）─────────
MINUTES_COMMENT_PROMPT = """下面给出实施工程师当日提交的实施/回访纪要（每条以 [编号] 标识，含分节原文）。
请对每条纪要生成五段式点评，面向管理层快速了解现场：
- problem_solution：本条纪要反映的问题与给出的方案要点
- today_work：当日实际完成事项的概括
- boss_view：客户老板/决策者关心什么、态度如何
- anomaly：风险点、异常信号或需上级关注的事项（无则给空串）
- tip：给实施/CSM 的下一步行动建议

要求：每段 ≤120 字；事实必须取材于纪要原文，不得编造或引入外部信息；异常不存在时输出空串。
返回 JSON：
{"items": [{"msgid": "输入编号原样返回", "problem_solution": "...", "today_work": "...",
"boss_view": "...", "anomaly": "...", "tip": "..."}]}
仅对输入的纪要条目输出，每条一项；msgid 必须原样使用输入编号，禁止改写或额外拼接。"""

# ── 1. 需求分析清单 ───────────────────────────────────
REQUIREMENT_PROMPT_TEMPLATE = """请从以下多群单日聊天记录（消息以 [编号] 标识）中提炼**可排期的客户需求**：
- 聚合同类客户问题为一条需求（问题汇总合并多条原话要点，不逐条罗列）
- 提炼为可排期的改进表述（做什么、解决什么），不复述抱怨
- 优先级口径：P1 影响业务主流程 / 多客户高频；P2 影响效率或体验；P3 单客户 / 低频
- 业务模块（module）自由归类：订单/采购/分拣/财务/商品/进销存/供应链/打印/标签/系统稳定性 等
- 负责组（group）必须从下列枚举中选择：{group_candidates}；确实无法判断时填 "待定"

返回 JSON（items ≤15 项，超出按 P1>P2>P3 优先保留）：
{{"items": [{{"issue_summary": "客户问题汇总(≤120字，同类问题聚合)", "requirement": "提炼需求(≤80字，可排期改进表述)", "priority": "P1|P2|P3", "module": "业务模块", "group": "负责组", "evidence_message_ids": ["输入编号", ...]}}]}}
仅保留有真实证据的条目（evidence_message_ids 使用输入编号）；不要输出客户名称/群名等来源字段（由系统从证据回填）。
没有可验证证据时返回空数组。"""


def build_requirement_prompt(group_names: List[str]) -> str:
    """
    组装需求分析清单 prompt，注入部门组枚举（含「待定」兜底）。

    :param group_names: 活跃部门组名列表（来自部门表）
    :type group_names: List[str]
    :return: 需求清单分析 prompt
    :rtype: str
    """
    candidates = [name.strip() for name in group_names if name and name.strip()]
    if "待定" not in candidates:
        candidates.append("待定")
    return REQUIREMENT_PROMPT_TEMPLATE.format(group_candidates="、".join(candidates))


# ── 1b. 诉求内容分析（2026-09 恢复，与需求清单并存）─────────
DEMAND_PROMPT = """请分析以下多群单日聊天记录（消息以 [编号] 标识），做两件事：
1) 提取客户咨询的主题分布与高频问题；
2) 将客户诉求按下列类别归类——
   - consultation：产品用法/活动规则/物流/价格/会员/售后流程咨询
   - feedback：故障报错/质量瑕疵/发货漏发/系统卡顿等反馈
   - complaint：服务态度差/处理慢/赔付不合理/宣传与实物不符等投诉
   - suggestion：新增功能/优化包装/调整活动等正向建议
   - order：询价/下单/催发货/改地址/退款等成交相关
   - irrelevant：灌水/广告/无关

返回 JSON（数量上限：topics ≤8 项、demands ≤15 项、top_questions ≤8 项，超出按 count 优先保留高频）：
{"topics": [{"topic": "主题词", "count": n, "sample_question": "代表问题(≤50字)", "evidence_message_ids": [...]}],
 "demands": [{"category": "上述类别", "title": "诉求标题", "detail": "说明(≤50字)", "evidence_message_ids": [...]}],
 "top_questions": [{"question": "高频问题", "count": n, "evidence_message_ids": [...]}]}
主题由你自由归纳，不预设固定分类；count 为近似次数；evidence_message_ids 使用输入编号。
没有可验证证据的条目必须省略。"""

# ── 跨块主题合并（分块时用）────────────────────────────
CONSOLIDATION_PROMPT = """以下是同一日、多个群/多个时段已提取的主题分布片段。请将它们合并为全局 TOP 主题分布（≤8 项，按 count 降序）。
返回 JSON：{"topics": [{"topic": "合并后主题词", "count": n, "sample_question": "代表问题(≤50字)", "evidence_message_ids": ["输入编号", ...]}]}
仍然只能使用出现过的输入编号；不得杜撰事实或证据。"""


# ── 2. 服务效果分析 ────────────────────────────────────
SERVICE_QUALITY_PROMPT = """请评估以下多群单日聊天记录中**客服侧**的服务处理质量：
- 一次性解决率（粗略估算，0-1 之间）
- 闭环情况（问题是否得到最终答复、是否二次追问）
- 话术短板（高频回答错误、口径不统一、推诿、专业知识盲区）

返回 JSON（issues ≤10 项，超出按严重度优先保留）：
{"resolution_rate": 0.0~1.0,
 "closed_loop_count": n,
 "unresolved_count": n,
 "issues": [{"category": "unresolved|repeat_question|vague_answer|shirk|knowledge_gap|slow_handling", "description": "问题描述(≤50字)", "staff_name": "员工名(可空)", "evidence_message_ids": [...]}],
 "script_shortcomings": ["话术短板1", "话术短板2"]}
仅保留有真实证据的条目；evidence_message_ids 使用输入编号。"""

# ── 3. 产品 / 活动问题 ─────────────────────────────────
PRODUCT_ISSUES_PROMPT = """请从以下多群单日聊天记录中识别产品/活动相关问题：
- 产品痛点、设计不合理、易误解的功能
- 活动 bug、文案歧义、玩法复杂
- 客户主动夸赞的亮点 / 普遍嫌弃的短板
- 应转给产品/流程改进的需求

返回 JSON（items ≤10 项，超出按 severity 优先保留）：
{"items": [{"kind": "product_pain|activity_bug|copy_ambiguity|feature_gap", "title": "问题标题", "detail": "建议如何改进(≤50字)", "severity": "low|medium|high", "evidence_message_ids": [...]}]}
仅保留有真实证据的条目（evidence_message_ids 使用输入编号），没有则返回空数组。"""


# ── 4. 合并批（两批共用同一份 transcript，降低重复输入 token）──
def build_customer_view_batch_prompt(group_names: List[str]) -> str:
    """
    组装客户视角批 prompt（顶层 key：requirement / demand）。

    :param group_names: 活跃部门组名列表
    :type group_names: List[str]
    :return: 客户视角批 prompt
    :rtype: str
    """
    return f"""请对以下多群单日聊天记录做客户视角两项分析，输出一个合并 JSON 对象（顶层 key：requirement / demand）。

【requirement - 需求分析清单】
{build_requirement_prompt(group_names).strip()}

【demand - 诉求内容分析】
{DEMAND_PROMPT.strip()}

返回 JSON 顶层结构：{{"requirement": <需求清单 JSON>, "demand": <诉求分析 JSON>}}
两个子对象分别遵循各自上述返回格式；两段都必须输出（无内容时对应数组为空）。"""


ISSUE_VIEW_BATCH_PROMPT = f"""请对以下多群单日聊天记录做问题视角的两项分析，输出一个合并 JSON 对象（两个顶层 key：service_quality / product_issues）。

【service_quality - 服务效果分析】
{SERVICE_QUALITY_PROMPT.strip()}

【product_issues - 产品/活动问题】
{PRODUCT_ISSUES_PROMPT.strip()}

返回 JSON 顶层结构：{{"service_quality": <服务效果 JSON>, "product_issues": <产品问题 JSON>}}
两个子对象分别遵循各自上述返回格式；两段都必须输出（无内容时对应数组为空）。"""


# ── 5. 全维度合批（CHAT_ANALYSIS_MERGE_BATCHES=true 时替代上面两批）──
def build_merged_view_batch_prompt(group_names: List[str]) -> str:
    """
    组装全维度合批 prompt（四个顶层 key：requirement / demand / service_quality / product_issues）。

    :param group_names: 活跃部门组名列表
    :type group_names: List[str]
    :return: 全维度合批 prompt
    :rtype: str
    """
    return f"""请对以下多群单日聊天记录做四项分析，输出一个合并 JSON 对象（四个顶层 key）。

【requirement - 需求分析清单】
{build_requirement_prompt(group_names).strip()}

【demand - 诉求内容分析】
{DEMAND_PROMPT.strip()}

【service_quality - 服务效果分析】
{SERVICE_QUALITY_PROMPT.strip()}

【product_issues - 产品/活动问题】
{PRODUCT_ISSUES_PROMPT.strip()}

返回 JSON 顶层结构：
{{"requirement": <需求清单 JSON>, "demand": <诉求分析 JSON>, "service_quality": <服务效果 JSON>, "product_issues": <产品问题 JSON>}}
四个子对象分别遵循各自上述返回格式；四段都必须输出（无内容时对应数组为空）。"""
