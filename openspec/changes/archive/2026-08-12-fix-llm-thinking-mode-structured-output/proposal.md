## Why

`daily_chat_analysis_report` 定时任务在切到 `deepseek-v4-flash` 后，每个 chunk 的结构化输出调用都被 DeepSeek 以 `400 Thinking mode does not support this tool_choice` 拒绝，导致第一层结构化输出形同虚设、所有 chunk 全量降级到 plain ainvoke + 围栏兜底，既损失了 schema 强约束，又因不稳定解析导致报告生成质量下降。需要根因修复结构化输出通道，并强化兜底链路的鲁棒性。

## What Changes

- **BREAKING（内部接口）**：`ChatAnalysisReportService._invoke_json` 第一层由 `with_structured_output(method="function_calling")` 改为 `method="json_mode"`（`response_format={"type": "json_object"}`），不再发送 `tools` / `tool_choice`，绕开 thinking mode 不兼容。
- 把目标 Pydantic schema 序列化为 JSON Schema 文本，以中文指令形式注入 system prompt（DeepSeek json_mode 不读 tools，需要 prompt 显式约束）。
- 第 2 层 plain ainvoke 兜底重写：解析或 Pydantic 校验失败时，把上次校验错误描述（`ValidationError.__str__` 摘要）回灌提示词，按固定 1 次的二次纠错重试（不与 `_invoke_with_retry` 的瞬态错误重试叠加）。
- 清理 `chat_analysis_report.py:236` 的 `get_llm().bind(request_timeout=LLM_CLIENT_SAFETY_TIMEOUT)` 写法：改为在 `LLMClient` 构造时一次性设置 `request_timeout`，并提供 `with_request_timeout(seconds)` 显式方法返回新实例（避免 `.bind()` 跨版本行为不一致）。
- 保留 `_invoke_with_retry` 对瞬态错误（超时 / 5xx / 429）的递增超时 + 抖动退避策略不变。
- 补充单元测试覆盖：json_mode 成功路径、json_mode 失败→plain ainvoke 成功、plain ainvoke 校验失败→纠错重试成功、纠错重试仍失败→抛出。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-item-attribution`：聊天分析报告的 LLM 调用契约从 function_calling 改为 json_mode；新增「Pydantic 校验失败 → 错误回灌提示词二次纠错」的需求条目。
- `llm-client`：明确 `LLMClient` 的 `request_timeout` 设置路径与覆盖语义，新增 `with_request_timeout(seconds)` 能力，禁止使用 `.bind(request_timeout=...)` 这类跨版本不稳定写法。

## Impact

- **代码**：
  - `backend/app/services/chat_analysis_report.py`（`_invoke_json` / `_invoke_with_retry` 调用链、相关提示词拼接、模块常量）
  - `backend/app/agents/chat_analysis_report/prompts.py`（在 SYSTEM_PROMPT 中追加 JSON Schema 文本与「只输出 JSON 对象」强约束）
  - `backend/app/core/llm_client.py`（`LLMClient.with_request_timeout`、`_build_client` 调整）
  - `backend/app/agents/llm.py`（如 `get_llm()` 需透传 timeout，对应调整）
- **依赖**：不新增第三方依赖；依赖 `langchain_openai.ChatOpenAI` 支持 `model_kwargs={"response_format": {"type": "json_object"}}` 或 `response_format` 构造参数（当前版本已支持）。
- **运行时行为**：DeepSeek 请求体不再带 `tools` / `tool_choice`；prompt 体积略增（JSON Schema 文本）；解析失败时多 1 次 LLM 调用，整体耗时影响可忽略。
- **配置**：无 `.env` 变更。
- **测试**：新增 `tests/unit/test_chat_analysis_report_invoke_json.py`；扩充 `tests/unit/test_llm_client.py` 覆盖 `with_request_timeout`。
