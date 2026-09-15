# chat-analysis-llm-invoker Specification

## Purpose
聊天分析 LLM 调用器：json_mode 结构化调用、瞬态重试、兜底纠错、分块并发与 token 用量提取记录。

## Requirements

### Requirement: json_mode 结构化调用

`invoke_json` SHALL 使用 `with_structured_output(method="json_mode")`（即 `response_format=json_object`）调用 LLM，不发送 tools/tool_choice；目标 JSON Schema SHALL 以文本形式注入 system prompt。json_mode 调用返回结果 SHALL 通过 Pydantic 模型校验后返回。

#### Scenario: json_mode 成功返回结构化结果

- **WHEN** LLM 对 json_mode 调用返回合法 JSON 且通过 Pydantic 校验
- **THEN** `invoke_json` 返回目标 Pydantic 模型实例

#### Scenario: provider 未走 json_mode 时围栏兜底

- **WHEN** 结构化调用返回字符串而非 Pydantic 实例（provider 未按 json_mode 处理）
- **THEN** 剥离外层 Markdown 代码围栏后重新做 Pydantic 校验并返回

### Requirement: 瞬态错误重试策略

`invoke_with_retry` SHALL 按以下策略重试：`asyncio.TimeoutError`、网络错误、HTTP 5xx、HTTP 429 视为瞬态错误可重试，最多重试 2 次；每次尝试的超时 SHALL 递增（首次 600s → 重试 1: 900s → 重试 2: 1200s，即基准 60/90/120s 的 10 倍）；底层客户端安全网超时 SHALL 为最大重试超时 +10s（1210s）；重试间隔 SHALL 按 attempt 倍数递增并附加随机抖动。HTTP 4xx（非 429）SHALL 立即上抛不重试；确定性输出错误（`ValidationError` / `JSONDecodeError` / `OutputParserException`）SHALL 立即上抛不重试。

#### Scenario: 瞬态超时后重试成功

- **WHEN** 首次调用触发 600s 超时，重试第 1 次成功
- **THEN** 返回成功结果，不向上抛异常

#### Scenario: 4xx 非限流错误立即上抛

- **WHEN** LLM API 返回 HTTP 402（Insufficient Balance）
- **THEN** 异常立即上抛，不消耗重试次数

#### Scenario: 重试耗尽后上抛最后一次异常

- **WHEN** 首次调用 + 2 次重试均超时
- **THEN** 最后一次的 `asyncio.TimeoutError` 被上抛

### Requirement: plain ainvoke 兜底与单次纠错

json_mode 链路失败后 SHALL 降级为 plain ainvoke + 围栏归一化 + Pydantic 校验；校验失败时 SHALL 把 ValidationError 摘要（截断至 500 字符）回灌提示词，触发恰好 1 次纠错重试；纠错重试内部仍享受瞬态错误重试；纠错调用本身失败时 SHALL 上抛首次校验异常；第二次校验仍失败时 SHALL 上抛第二次校验异常。

#### Scenario: json_mode 失败后 plain ainvoke 成功

- **WHEN** json_mode 结构化调用抛出异常，plain ainvoke 返回可通过围栏归一化校验的 JSON
- **THEN** 返回 Pydantic 模型实例并记录降级 WARNING 日志

#### Scenario: 校验失败触发一次纠错后成功

- **WHEN** plain ainvoke 返回内容校验失败，纠错重试返回合法 JSON
- **THEN** 返回校验后的实例，不递归继续纠错

#### Scenario: 纠错调用本身失败保留首次异常

- **WHEN** 纠错重试的 LLM 调用抛出瞬态异常（重试耗尽）
- **THEN** 上抛首次校验异常（保留可定位信息）

### Requirement: 并发 map_reduce 分块调用

`map_invoke` SHALL 使用 `asyncio.Semaphore`（并发上限 200）对每个文本块并发调用 `invoke_json`；单块失败 SHALL 记录日志后丢弃该块，不阻断其他块；返回结果 SHALL 仅含成功块且顺序与输入一致。

#### Scenario: 单块失败不影响其他块

- **WHEN** 3 个文本块中第 2 块调用失败
- **THEN** 返回第 1、3 块的结果，顺序与输入一致，第 2 块失败被记录为 WARNING

#### Scenario: 并发受信号量限制

- **WHEN** 传入 300 个文本块
- **THEN** 任意时刻最多 200 个 `invoke_json` 调用在执行

### Requirement: JSON 输出格式强约束注入

`build_json_mode_system_prompt` 注入的格式约束 SHALL 显式包含：输出必须且只能是一个合法 JSON 对象、禁止 Markdown 围栏与任何解释/前后缀文本、字符串必须双引号且内部引号转义、数组与对象必须闭合。SYSTEM_PROMPT 与维度合并 prompt SHALL 同步强调 JSON-only 要求。

#### Scenario: system prompt 含逐条 JSON 规则

- **WHEN** 构造 json_mode system prompt
- **THEN** 注入的约束文本包含合法 JSON 对象、禁止围栏/解释、引号转义、闭合校验等逐条规则

### Requirement: transcript 切分

`split_transcript` SHALL 使用 `RecursiveCharacterTextSplitter` 把超长 transcript 切分为不超过单块字符预算（`MAX_TRANSCRIPT_CHARS`）的文本块，块顺序与原文一致；不超预算时返回单块原文。

#### Scenario: 超长文本被切分

- **WHEN** transcript 长度超过单块字符预算
- **THEN** 返回多个文本块，每块不超过预算，拼接顺序与原文一致

#### Scenario: 短文本不切分

- **WHEN** transcript 长度不超过单块字符预算
- **THEN** 返回仅含原文一个元素的列表

### Requirement: Token 用量提取与记录

`invoke_json` SHALL 通过 `with_structured_output(..., include_raw=True)` 获取 raw AIMessage，并从 `usage_metadata`（`input_tokens` / `output_tokens` / `total_tokens`）提取真实 token 用量；plain ainvoke 路径 SHALL 直接读取响应的 `usage_metadata`。每次成功调用 SHALL 记录含用量标签与 token 数的结构化日志。`include_raw=True` 模式下解析失败 SHALL 显式检查 `parsing_error` 并按异常语义上抛（保持降级链路触发条件不变）。

#### Scenario: json_mode 调用成功记录真实用量

- **WHEN** 一次 json_mode 调用成功返回且 raw AIMessage 含 `usage_metadata={input_tokens: 1000, output_tokens: 200, total_tokens: 1200}`
- **THEN** 记录一条包含 label、input=1000、output=200、total=1200 的用量日志

#### Scenario: provider 未返回 usage_metadata 时安全降级

- **WHEN** LLM 响应不含 `usage_metadata`
- **THEN** 用量记为 0 或缺失字段，不抛异常，不影响调用结果返回

#### Scenario: include_raw 解析失败仍触发降级链路

- **WHEN** `include_raw=True` 返回的 dict 中 `parsing_error` 非空
- **THEN** invoke_json 按解析失败语义处理（进入 plain ainvoke 兜底），而非静默返回空结果

### Requirement: 用量按维度聚合与报告级汇总

invoker SHALL 提供 `UsageTracker` 累计器：`map_invoke` SHALL 在全部 chunk 完成后输出该维度的用量聚合日志（调用数、input/output/total 合计）；service SHALL 能在报告（时段）结束时输出覆盖全部维度 + 意图分类的用量汇总日志。

#### Scenario: map_invoke 输出维度聚合

- **WHEN** 某维度 3 个 chunk 调用全部完成
- **THEN** 输出一条该维度的聚合日志，含 calls=3 与三个 chunk 的 token 合计

#### Scenario: 报告级用量汇总

- **WHEN** `process_slot` 全部分析完成
- **THEN** 输出该时段所有 LLM 调用的用量汇总日志（按维度分列 + 总计）

### Requirement: 模块独立于业务编排

invoker SHALL 以模块级函数形式提供（不依赖 `ChatAnalysisReportService` 实例状态）；LLM 相关常量（并发上限、重试次数、递增超时表、客户端安全网超时、退避基数、纠错摘要预算）SHALL 定义于该模块并导出，供 service 与测试引用。

#### Scenario: service 通过模块函数调用 LLM

- **WHEN** `ChatAnalysisReportService` 执行 6 维分析或意图分类
- **THEN** LLM 调用经 invoker 模块函数完成，service 不再持有 LLM 调用实现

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
