# LLM 调用器容错解析与失败块二分重试

## ADDED Requirements

### Requirement: 逐项容错解析

`invoke_json` SHALL 支持条目级容错模式（`item_lenient`）：原始 JSON 解析成功后，对列表字段逐条执行 Pydantic 校验，校验失败的条目剔除并记 warning（含条目摘要与剔除计数），其余条目正常返回；MUST NOT 因单条目校验失败使整块进入降级链路。意图分类调用 SHALL 启用该模式。

#### Scenario: 单条坏项不再炸整块

- **WHEN** 某意图分块返回 50 条 items，其中 1 条缺少 intent 字段（msgid 抄写错位）
- **THEN** 该条被剔除并记 warning，其余 49 条正常返回，不触发 plain ainvoke 整块重调

### Requirement: 失败块二分重试

`map_invoke` 中某块经完整降级链路仍失败时，SHALL 对该块执行对半切分重试（transcript 块按字符对半、意图块按消息条数对半，递归至最小粒度），子块结果按原顺序合并；仅当最小粒度子块仍失败时才丢弃该块并记 warning。MUST NOT 在存在未尝试的切分路径时静默丢弃整块。

#### Scenario: 父块失败子块成功

- **WHEN** 某维度分块因输出异常整体失败，对半切分后两个子块均成功
- **THEN** 该块结果由两个子块合并而成，无数据丢失、无丢弃告警

### Requirement: 失败调用用量入账

`invoke_json` 的 json_mode 解析失败分支 SHALL 在进入降级链路前记录本次已消费调用的 token 用量（该 token 已实际计费）；`UsageTracker` SHALL 增加 `wasted_calls` / `wasted_output_tokens` 统计并在用量聚合日志中呈现，保证日志折算费用与账单一致。

#### Scenario: 降级损耗可观测

- **WHEN** 某块 json_mode 调用返回无法解析的输出后降级 plain ainvoke 成功
- **THEN** 两次调用的 token 均记入用量（后者计入正常、前者计入 wasted），聚合日志可区分
