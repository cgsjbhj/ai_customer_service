# 聊天分析 LLM 费用控制

## ADDED Requirements

### Requirement: msgid 短编号映射

LLM 调用的 transcript 与意图分类输入 SHALL 使用 date 级短编号（如 `m1a2f`）替代原始 msgid（44 字符数字串）；LLM 返回结果中的 `msgid` / `evidence_message_ids` SHALL 在解析后回映射为真实 msgid，回映射失败的条目按无证据条目剔除。映射 MUST 在单次报告生成周期内保持稳定且双向一致。

#### Scenario: 往返一致

- **WHEN** transcript 以短编号送入 LLM，返回条目引用这些短编号
- **THEN** 回映射后条目的 msgid / evidence_message_ids 与源消息真实 msgid 完全一致

#### Scenario: 引用未知短编号

- **WHEN** LLM 返回条目引用了输入中不存在的短编号
- **THEN** 该条目按无证据剔除并记 warning，不阻断同块其它条目

### Requirement: 确定性意图预过滤

启用 `CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED`（默认 True）时，纯文本长度 ≤8 字且命中收尾词表（好的/收到/谢谢/嗯嗯/OK 等）的客户消息 SHALL 直接归类 acknowledgment、图片/空内容消息归类 noise，不送 LLM 分类；其余消息照常送 LLM。预过滤结果 MUST 与 LLM 分类结果合并为同一排除集。

#### Scenario: 明确保守回复不送 LLM

- **WHEN** 客户消息内容为「好的收到」
- **THEN** 该消息在意图分类 LLM 调用的输入中不存在，且被并入排除集

### Requirement: 输出规模约束

提示词与 schema SHALL 对输出规模施加硬性约束：意图条目不输出 reason 字段、`intent` 为枚举；`detail` / `sample_question` / `description` 限长 ≤50 字；单块 topics ≤8、demands ≤15、issues ≤10、product items ≤10。`PROMPT_VERSION` SHALL 随之升版（v4）。

#### Scenario: 意图输出仅含必要字段

- **WHEN** 意图分类调用返回
- **THEN** 输出条目仅含 msgid（短编号）与 intent 枚举值，无 reason 字段

### Requirement: 日费用可观测

用量日志 SHALL 在既有「LLM 用量聚合 / LLM 用量汇总」基础上，呈现 date 级汇总与降级损耗（`wasted_calls` / `wasted_output_tokens`），使日费用可从日志直接折算并与预算（<10 元/日）比对。

#### Scenario: 日志可直接核算费用

- **WHEN** 日报任务完成
- **THEN** 日志含当日全部 LLM 调用的 input/output token 汇总与 wasted 部分，按单价折算即得日费用
