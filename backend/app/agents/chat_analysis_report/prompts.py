#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: prompts.py
# @Author: 万思磊
# @Date: 2026/7/31
# @Desc: 聊天分析报告 LLM 提示词（消息意图分类 + 6 维分析）

PROMPT_VERSION = "v2"

SYSTEM_PROMPT = """你是客服运营分析助手。仅根据给出的群聊消息生成 JSON 对象，不得补充会话外事实。
不要返回 Markdown、解释、引用原文或额外字段。所有 evidence_message_ids 必须是输入消息中实际出现的 msgid；没有可验证证据的条目必须省略。"""

# ── 0. 消息意图分类（用于过滤收尾话术，提升时效统计准确性）─────────
INTENT_CLASSIFY_PROMPT = """下面给出多个群的某日客户消息（sender_type=3）。请逐条判断其意图：
- consultation：真实提问/咨询/求助（需要客服回复）
- acknowledgment：收尾/确认/客套（如"好的""谢谢啦""嗯嗯""收到""明白了"，不需要再回复）
- noise：表情、灌水、无意义内容

返回 JSON：{"items": [{"msgid": "...", "intent": "consultation|acknowledgment|noise", "reason": "简短理由"}]}
仅对输入的客户消息分类，每条输出一项。acknowledgment 与 noise 会被排除出回复时效统计。"""

# ── 1. 诉求内容分析 ────────────────────────────────────
DEMAND_PROMPT = """请分析以下多群单日聊天记录，做两件事：
1) 提取客户咨询的主题分布与高频问题；
2) 将客户诉求按下列类别归类——
   - consultation：产品用法/活动规则/物流/价格/会员/售后流程咨询
   - feedback：故障报错/质量瑕疵/发货漏发/系统卡顿等反馈
   - complaint：服务态度差/处理慢/赔付不合理/宣传与实物不符等投诉
   - suggestion：新增功能/优化包装/调整活动等正向建议
   - order：询价/下单/催发货/改地址/退款等成交相关
   - irrelevant：灌水/广告/无关

返回 JSON：
{"topics": [{"topic": "主题词", "count": n, "sample_question": "代表问题", "evidence_message_ids": [...]}],
 "demands": [{"category": "上述类别", "title": "诉求标题", "detail": "说明", "evidence_message_ids": [...]}],
 "top_questions": [{"question": "高频问题", "count": n, "evidence_message_ids": [...]}]}
主题由你自由归纳，不预设固定分类；count 为近似次数。没有可验证证据的条目必须省略。"""

# ── 2. 客户情绪分析 ────────────────────────────────────
SENTIMENT_PROMPT = """请逐条分析以下多群单日聊天记录中**客户消息**的情绪倾向，并指向具体员工（若涉及）。
仅对带有明显情绪色彩的客户发言产出条目（中性客观提问可跳过）。
返回 JSON：
{"summary": {"positive_count": n, "neutral_count": n, "negative_count": n, "high_intensity_negative": n},
 "items": [{"polarity": "positive|neutral|negative", "intensity": "low|medium|high", "category": "compliment|criticism|complaint|recommendation", "target_staff_name": "员工名(可空)", "target_wx_user_id": "员工userid(可空)", "content": "客户原话摘要", "customer_wx_user_id": "该客户消息发送人 userid", "roomid": "该消息所在群 roomid", "evidence_message_ids": [该条客户消息的 msgid]}]}
- intensity：负面烈度，high=愤怒/威胁差评/投诉工商/集体维权
- high_intensity_negative：summary 中统计 polarity=negative 且 intensity=high 的条数
- customer_wx_user_id / roomid / evidence_message_ids 必须从输入消息中如实摘取（消息头格式 [msgid] time sender(type)，群头 ===== 群: name (roomid) =====）
仅保留有真实证据的条目。"""

# ── 3. 服务效果分析 ────────────────────────────────────
SERVICE_QUALITY_PROMPT = """请评估以下多群单日聊天记录中**客服侧**的服务处理质量：
- 一次性解决率（粗略估算，0-1 之间）
- 闭环情况（问题是否得到最终答复、是否二次追问）
- 话术短板（高频回答错误、口径不统一、推诿、专业知识盲区）

返回 JSON：
{"resolution_rate": 0.0~1.0,
 "closed_loop_count": n,
 "unresolved_count": n,
 "issues": [{"category": "unresolved|repeat_question|vague_answer|shirk|knowledge_gap|slow_handling", "description": "问题描述", "staff_name": "员工名(可空)", "evidence_message_ids": [...]}],
 "script_shortcomings": ["话术短板1", "话术短板2"]}
仅保留有真实证据的条目。"""

# ── 4. 产品 / 活动问题 ─────────────────────────────────
PRODUCT_ISSUES_PROMPT = """请从以下多群单日聊天记录中识别产品/活动相关问题：
- 产品痛点、设计不合理、易误解的功能
- 活动 bug、文案歧义、玩法复杂
- 客户主动夸赞的亮点 / 普遍嫌弃的短板
- 应转给产品/流程改进的需求

返回 JSON：
{"items": [{"kind": "product_pain|activity_bug|copy_ambiguity|feature_gap", "title": "问题标题", "detail": "建议如何改进", "severity": "low|medium|high", "evidence_message_ids": [...]}]}
仅保留有真实证据的条目，没有则返回空数组。"""

# ── 5. 社群风险分析 ────────────────────────────────────
RISK_PROMPT = """请扫描以下多群单日聊天记录，识别社群风险信号：
- 广告/微商引流/竞品推广
- 抱团维权、集体质疑、群体性投诉
- 客户争吵、人身攻击、散播不实谣言等违规
- 整体群氛围描述（答疑工具型 / 高活跃忠实型 / 沉寂型 等）

返回 JSON：
{"group_atmosphere": "整体氛围一句话描述",
 "items": [{"kind": "advertisement|public_opinion|group_complaint|violation|competitor", "description": "事件描述", "severity": "low|medium|high", "evidence_message_ids": [...]}]}
仅保留有真实证据的条目。"""

# ── 6. 客户分层画像 ────────────────────────────────────
SEGMENTATION_PROMPT = """请根据以下多群单日聊天记录中客户的发言内容，给**活跃客户**打分层标签：
- novice：小白用户（大量基础提问）
- veteran：资深老客（专业提问 + 提优化建议）
- picky：挑剔型客户（极易产生不满/多次吐槽）
- fan：忠实粉丝（主动维护品牌/推荐产品）
- bargain_hunter：薅羊毛用户（只关注优惠活动）
- regular：普通客户（无明显特征）

返回 JSON：
{"items": [{"customer_wx_user_id": "企微userid", "customer_name": "客户名(可空)", "tag": "上述标签", "reason": "打标签依据", "message_count": n}]}
仅对发言数较多的活跃客户打标签，message_count 为该客户当日近似发言数。"""

# ── 跨块主题合并（分块时用）────────────────────────────
CONSOLIDATION_PROMPT = """以下是同一日、多个群/多个时段已提取的主题分布片段。请将它们合并为全局 TOP 主题分布。
返回 JSON：{"topics": [{"topic": "合并后主题词", "count": n, "sample_question": "代表问题", "evidence_message_ids": ["msgid", ...]}]}
仍然只能使用出现过的 evidence_message_ids；不得杜撰事实或证据；按 count 降序。"""

# ── 7. 六维合并批（3+3 两批共用同一份 transcript，降低重复输入 token）──
CUSTOMER_VIEW_BATCH_PROMPT = f"""请对以下多群单日聊天记录做客户视角的三项分析，输出一个合并 JSON 对象（三个顶层 key：demand / sentiment / segmentation）。

【demand - 诉求内容分析】
{DEMAND_PROMPT.strip()}

【sentiment - 客户情绪分析】
{SENTIMENT_PROMPT.strip()}

【segmentation - 客户分层画像】
{SEGMENTATION_PROMPT.strip()}

返回 JSON 顶层结构：{{"demand": <诉求分析 JSON>, "sentiment": <情绪分析 JSON>, "segmentation": <客户分层 JSON>}}
三个子对象分别遵循各自上述返回格式；三段都必须输出（无内容时对应数组为空）。"""

ISSUE_VIEW_BATCH_PROMPT = f"""请对以下多群单日聊天记录做问题视角的三项分析，输出一个合并 JSON 对象（三个顶层 key：service_quality / product_issues / risk）。

【service_quality - 服务效果分析】
{SERVICE_QUALITY_PROMPT.strip()}

【product_issues - 产品/活动问题】
{PRODUCT_ISSUES_PROMPT.strip()}

【risk - 社群风险分析】
{RISK_PROMPT.strip()}

返回 JSON 顶层结构：{{"service_quality": <服务效果 JSON>, "product_issues": <产品问题 JSON>, "risk": <风险分析 JSON>}}
三个子对象分别遵循各自上述返回格式；三段都必须输出（无内容时对应数组为空）。"""
