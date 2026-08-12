## ADDED Requirements

### Requirement: 聊天分析 LLM 结构化输出走 json_mode

`ChatAnalysisReportService._invoke_json` 在调用 DeepSeek（含 `deepseek-v4-flash` 等 thinking-mode 默认开启的模型）时 SHALL 使用 `with_structured_output(payload_model, method="json_mode")`，对应请求体 MUST 携带 `response_format={"type": "json_object"}`，MUST NOT 携带 `tools` 或 `tool_choice` 字段。

#### Scenario: json_mode 调用 deepseek-v4-flash 不触发 thinking mode 400

- **WHEN** 定时任务 `daily_chat_analysis_report` 在 `deepseek-v4-flash` 上执行任意 chunk 的意图分类或 6 维分析
- **THEN** LLM 请求体不含 `tool_choice`，DeepSeek 返回 200 与合法 JSON 文本，不再出现 `Thinking mode does not support this tool_choice`

#### Scenario: json_mode 成功返回并通过 Pydantic 校验

- **WHEN** `_invoke_json(SYSTEM_PROMPT, user_prompt, IntentClassificationResult)` 在 json_mode 下成功返回
- **THEN** LangChain 自动用 `IntentClassificationResult.model_validate_json` 校验响应，校验通过后返回 payload_model 实例

### Requirement: JSON Schema 文本注入 system prompt

`_invoke_json` SHALL 调用 `payload_model.model_json_schema()` 生成目标 schema 文本，并拼接到 system prompt 末尾，附带中文强约束："必须输出符合以下 JSON Schema 的纯 JSON 对象，不要 Markdown、不要解释、不要围栏"。schema 拼接逻辑 MUST 集中在 `_invoke_json`，禁止散落到各维度 prompt 文件。

#### Scenario: system prompt 携带 schema 文本

- **WHEN** `_invoke_json` 以 `IntentClassificationResult` 为 payload_model 构造消息
- **THEN** SystemMessage 的 content 包含 `IntentClassificationResult` 的 JSON Schema 文本（含 `properties` / `required` 等关键字）

### Requirement: Pydantic 校验失败的二次纠错重试

当第 1 层 json_mode 失败降级到第 2 层 plain ainvoke 后，围栏归一化 + Pydantic 校验失败时，系统 SHALL 把上次 `ValidationError` 的摘要文本（前 500 字）追加到用户提示词末尾，重新调用 1 次 plain ainvoke，再次走围栏归一化 + Pydantic 校验。纠错重试 MUST 固定为 1 次，MUST NOT 与 `_invoke_with_retry` 的瞬态错误重试叠加。二次纠错仍失败时 SHALL 抛出最后一次异常。

#### Scenario: plain ainvoke 校验失败后纠错成功

- **WHEN** 第 1 次 plain ainvoke 输出经 Pydantic 校验失败（如缺字段、类型不符），纠错重试的输出校验通过
- **THEN** `_invoke_json` 返回纠错后的 payload_model 实例，不抛异常

#### Scenario: 纠错重试仍失败

- **WHEN** 二次纠错输出的 Pydantic 校验仍失败
- **THEN** `_invoke_json` 抛出最后一次 `ValidationError`，由上层捕获并记录

#### Scenario: 瞬态错误重试不叠加

- **WHEN** plain ainvoke 在 `_invoke_with_retry` 内部已经因 5xx 退避重试过
- **THEN** Pydantic 校验阶段触发的二次纠错只重试 1 次，不会因瞬态重试已发生而跳过，也不会叠加成"瞬态 × 纠错"组合重试


### Requirement: 确定性输出错误不进入瞬态重试

`_invoke_with_retry` SHALL 将以下"确定性输出错误"识别为不可重试，首次出现即上抛，MUST NOT 消耗 `LLM_MAX_RETRIES`：

- `langchain_core.exceptions.OutputParserException`
- `pydantic.ValidationError`
- `json.JSONDecodeError`

理由：相同 prompt + seed 下模型输出可复现，重试同 prompt 必复现同一错误，纯粹浪费配额。正确处理路径是上抛到 `_invoke_json` 的外层 except，由 plain ainvoke + 二次纠错链路切换上下文（含错误摘要）后重试。

其它未知异常仍按可重试处理（保守策略，避免漏掉新型瞬态错误）。`asyncio.TimeoutError` / `APIStatusError` 5xx / 429 的既有重试行为不变。

#### Scenario: OutputParserException 立即上抛

- **WHEN** structured.ainvoke 在解析模型 JSON 输出时抛 `OutputParserException`（如模型漏闭合引号）
- **THEN** `_invoke_with_retry` 立即上抛，`coro_factory` 仅被调用 1 次；外层 `_invoke_json` 的 except 捕获后降级到 plain ainvoke + 二次纠错

#### Scenario: ValidationError 立即上抛

- **WHEN** plain ainvoke 输出经 `_strip_code_fence + model_validate_json` 抛 `pydantic.ValidationError`
- **THEN** 该异常由 `_plain_ainvoke_with_correction` 捕获并触发纠错重试，而 NOT 被 `_invoke_with_retry` 当作瞬态错误重试

#### Scenario: TimeoutError 仍按瞬态重试

- **WHEN** `asyncio.wait_for` 触发 `asyncio.TimeoutError`
- **THEN** `_invoke_with_retry` 仍按 `LLM_MAX_RETRIES` 退避重试（行为不变）


### Requirement: 意图分类按消息条数切分 chunk

`_classify_message_intents` SHALL 用 `_pack_customer_messages_for_intent` 按**客户消息条数**打包 chunk，每个 chunk 最多容纳 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`（默认 50）条客户消息。MUST NOT 再用 `_split_transcript`（按字符数）切分意图分类输入。

理由：意图分类的 LLM 输出条目数与输入消息条数 1:1，按字符切分时单 chunk 仍可能含 100+ 条 → 输出 ~10KB → DeepSeek json_mode 在长输出下偶发漏闭合引号。按消息条数切分把单次输出控制在 ~5KB。

跨 chunk 边界的群，新 chunk 开头 SHALL 重新 emit 该群的群头（`===== 群: <name> =====`），保证模型能看到每条消息所属群。

#### Scenario: 单群消息数等于上限

- **WHEN** 某群客户消息数正好等于 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`
- **THEN** 产出 1 个 chunk，包含全部消息

#### Scenario: 单群消息数超过上限

- **WHEN** 某群客户消息数为 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK + 5`
- **THEN** 产出 2 个 chunk；第 2 个 chunk 第一行是该群群头（重新 emit），后续 5 行是该群剩余消息

#### Scenario: 每个 chunk 不超过上限

- **WHEN** 输入含 5 个群各 30 条客户消息（共 150 条）
- **THEN** 至少产出 3 个 chunk，每个 chunk 中以 `[` 开头的消息行数 ≤ `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`

#### Scenario: 无客户消息返回空

- **WHEN** 所有群的客户消息都为 0（仅客服消息）
- **THEN** 返回空 chunk 列表与空 msgid 集合，`_classify_message_intents` 短路返回空排除集合
