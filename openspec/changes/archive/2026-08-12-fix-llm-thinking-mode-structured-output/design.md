## Context

`daily_chat_analysis_report` 定时任务在 `deepseek-v4-flash` 上每个 chunk 都抛 `openai.BadRequestError: 400 - 'Thinking mode does not support this tool_choice'`。

根因链：
1. `ChatAnalysisReportService._invoke_json`（`backend/app/services/chat_analysis_report.py:216-265`）第一层调用 `llm.with_structured_output(payload_model, method="function_calling")`。
2. `with_structured_output(method="function_calling")` 在 LangChain 中会向请求体注入 `tools=[...]` 与 `tool_choice="required"`。
3. `deepseek-v4-flash` 默认开启 **thinking mode**，DeepSeek 官方契约：thinking 模式下不允许携带 `tool_choice`，直接 400。
4. 400 被 `_invoke_with_retry` 视为不可恢复直接抛出（`chat_analysis_report.py:194-196`），外层 except 触发降级。
5. 所有 chunk 全量降级到 plain ainvoke + 围栏兜底，schema 强约束失效。

附加隐患：`chat_analysis_report.py:236` 的 `get_llm().bind(request_timeout=LLM_CLIENT_SAFETY_TIMEOUT)` 跨 langchain-openai 版本行为不一致（`request_timeout` 是构造参数，`bind()` 在多数版本中会把它塞进 `model_kwargs` 当成请求体字段而非 HTTP 超时）。

约束：
- 后端全异步，禁止同步阻塞调用。
- 不引入新第三方依赖。
- 不改动前后端契约的对外 API（仅内部接口语义变化）。
- DeepSeek 的 json_mode 不读 `tools`，需要把 schema 文本写进 prompt。

## Goals / Non-Goals

**Goals:**

- 消除 thinking mode 400，让结构化输出通道在 `deepseek-v4-flash` 上稳定可用。
- 在 LLM 输出格式不合规时，通过"错误回灌提示词"二次纠错，提升兜底成功率。
- 清理 `request_timeout` 的不稳定写法，提供清晰、版本无关的超时覆盖 API。

**Non-Goals:**

- 不替换 DeepSeek 为其他模型。
- 不改造意图分类以外的 6 维分析 prompt 业务语义。
- 不重写 `_invoke_with_retry` 对瞬态错误的退避策略。
- 不引入 LangGraph 节点编排改动。
- 不动前端。

## Decisions

### Decision 1：第一层结构化输出统一改为 `method="json_mode"`

**选择**：`with_structured_output(payload_model, method="json_mode")`。

**理由**：
- json_mode 走 `response_format={"type": "json_object"}` 通道，不发送 `tools` / `tool_choice`，从根本上规避 thinking mode 不兼容。
- DeepSeek 官方明确支持 `response_format=json_object`。
- LangChain 内部对 json_mode 的输出会自动调用 Pydantic 校验，保留 schema 强约束体验。

**备选与为什么不选**：
- *关 thinking mode（`extra_body={"thinking": {"type": "disabled"}}`）*：依赖 DeepSeek 私有字段名，未来可能变；且其他模型无此字段，可移植性差。
- *直接砍掉第一层*：丧失 schema 强约束，所有 chunk 退化为 plain ainvoke。
- *改用其他模型*：超出本次范围。

### Decision 2：JSON Schema 文本注入 system prompt

**选择**：在 `_invoke_json` 内根据 `payload_model` 动态生成 JSON Schema 文本（`payload_model.model_json_schema()` 序列化），追加到 system prompt 末尾，加中文强约束："必须输出符合以下 JSON Schema 的纯 JSON 对象，不要 Markdown、不要解释、不要围栏"。

**理由**：
- json_mode 仅约束"输出是合法 JSON"，不约束结构。模型需要从 prompt 中知道目标结构。
- 把 schema 拼接逻辑放在 `_invoke_json` 内（而不是各 prompt 文件里），一处实现所有维度复用。

**备选**：把 schema 硬编码进每个 prompt → 重复代码、维护成本高、schema 漂移风险。

### Decision 3：第 2 层兜底链路重写 + 错误回灌二次纠错

**选择**：plain ainvoke → 围栏归一化 → Pydantic 校验。校验失败时，把上一次的 `ValidationError` 摘要（前 500 字）拼到用户提示词末尾，再调用 1 次 plain ainvoke，再走围栏归一化 + Pydantic 校验。纠错仍失败则抛出。

**重试边界**：
- 纠错重试固定 1 次，**不**与 `_invoke_with_retry`（瞬态错误重试）叠加。
- 纠错重试本身仍走 `_invoke_with_retry`，享受超时/5xx/429 退避。

**为什么不在第一层（json_mode）做纠错**：json_mode 已经 schema 强约束，输出非合法 JSON 的概率极低；且 json_mode 失败通常是 API 级问题，重试无用。纠错只针对 plain ainvoke 这种 LLM 文本输出的兜底场景。

### Decision 4：`request_timeout` 写法清理

**选择**：
- `LLMClient` 新增方法 `with_request_timeout(seconds: int) -> "LLMClient"`：返回一个新的 `LLMClient` 实例（不同 timeout → 不同单例 key 扩展为 `(base_url, model, request_timeout)`）。
- `LLMClient._build_client` 继续在构造 `ChatOpenAI` 时直接传 `request_timeout`（唯一权威路径）。
- 删除 `_invoke_json` 中的 `.bind(request_timeout=...)`。
- `LLM_CLIENT_SAFETY_TIMEOUT` 由 `LLMClient.with_request_timeout(LLM_CLIENT_SAFETY_TIMEOUT)` 注入。

**备选**：保留 `.bind()` 但显式传 `model_kwargs={}` 兜底 → 仍依赖版本行为，未来升级 langchain-openai 可能再次踩坑。

### Decision 5：单例 key 扩展（Decision 4 的副作用）

`LLMClient._instances` 的 key 由 `(base_url, model)` 扩展为 `(base_url, model, request_timeout)`，避免不同 timeout 需求的调用方共享同一 `ChatOpenAI` 实例。

**向后兼容**：所有现有调用方仍走 `get_llm()` / `get_llm_client()`，使用默认 `settings.LLM_REQUEST_TIMEOUT`，无感知。

### Decision 6：确定性输出错误不进入瞬态重试（P0 补丁）

**触发**：线上冒烟发现 DeepSeek json_mode 在长输出（100+ 条意图）时偶发漏闭合引号 → `OutputParserException` → `_invoke_with_retry` 把它当未知异常重试 3 次（同 prompt 必复现）→ 浪费配额 + 拖长失败链路。

**选择**：在 `_invoke_with_retry` 的 `except Exception` 之前显式 catch 一组"确定性输出错误"元组：

```python
_NON_RETRYABLE_OUTPUT_ERRORS = (
    pydantic.ValidationError,
    json.JSONDecodeError,
    langchain_core.exceptions.OutputParserException,
)
```

捕获后立即 raise，不进入退避循环。这些异常由外层 `_invoke_json` 的 except 捕获，走 plain ainvoke + 二次纠错链路（含错误摘要回灌）重试 —— 这才是正确的纠错路径。

**为什么不重试**：相同 prompt + seed 下模型输出可复现；retry 只是 3x 配额浪费。`temperature > 0` 理论上有概率产出不同结果，但长输出下犯错概率高，期望收益不抵成本。

**备选与为什么不选**：
- *在 `_invoke_with_retry` 内针对这些异常做有限重试（如 1 次）*：仍可能复现，不如直接交给纠错链路切换上下文。
- *完全不分类，全靠纠错链路*：会增加一次外层兜底调用（plain ainvoke），而 plain ainvoke 路径在 `_invoke_with_retry` 内同样会被这些异常首次击中即跳出 —— 实际效果一致，但语义不如显式分类清晰。

### Decision 7：意图分类按消息条数切分 chunk（中长期补丁）

**触发**：同 Decision 6。根因之一是单 chunk 输出过大（100+ 条意图 → ~10KB JSON）超出 DeepSeek json_mode 稳定区间。

**选择**：新增 `_pack_customer_messages_for_intent(groups)` 方法，按**消息条数**打包 chunk，每块 ≤ `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK = 50` 条。替换原 `_classify_message_intents` 中 `_split_transcript(text)`（按字符数）的切分路径。

**关键细节**：跨 chunk 边界的群，新 chunk 开头重新 emit 该群群头 `===== 群: <name> =====`，保证模型能看到每条消息所属群。

**为什么按消息条数而非字符数**：意图分类的 LLM 输出条目数与输入消息条数 1:1，输出复杂度随条数线性增长。按字符数切分时，若消息平均长度短（如客户只发"好的""嗯"），单 chunk 仍可能含 100+ 条 → 输出仍超 5KB。按条数切分直接控制输出规模。

**为什么 50 条**：每条意图输出约 ~80 字节（`msgid` ~40 + `intent` ~15 + `reason` ~25 + JSON 结构开销），50 条 ≈ 4KB，留足 schema 头尾与字段冗余。可根据线上观测调整。

**备选**：
- *全局调小 `MAX_TRANSCRIPT_CHARS`*：会影响其它 6 维分析（它们看会话上下文，更依赖大窗口）。
- *去掉意图 `reason` 字段*：可减输出体积，但损失可解释性；保留以便人工抽查。
- *改用 function_calling（绕过 json_mode）*：与 Decision 1 冲突（thinking mode 不兼容），不可行。

## Risks / Trade-offs

- **[Risk] DeepSeek json_mode 偶发返回带中文围栏或前后噪声** → Mitigation：保留 `_strip_code_fence` 归一化；plain ainvoke + 二次纠错作为兜底链路。
- **[Risk] prompt 体积膨胀（JSON Schema 文本）** → Mitigation：单 chunk 已有 12000 字符上限，schema 文本约 1-2KB，占比可忽略；如未来 schema 增大可裁剪 `$defs` / 描述字段。
- **[Risk] 二次纠错增加 LLM 调用次数（成本）** → Mitigation：仅在 plain ainvoke 校验失败时触发，预期命中率 > 50% 即净收益；固定 1 次不无限重试。
- **[Risk] `LLMClient` 单例 key 扩展导致老代码隐式行为变化** → Mitigation：key 扩展只新增维度，老调用方使用默认 timeout，仍命中同一实例；新增单元测试覆盖。
- **[Trade-off] json_mode 不强制 schema，理论上模型可能输出结构正确但语义偏离** → 已有 Pydantic 校验 + 业务层证据校验（`_filter_evidence`）兜底，可接受。

## Migration Plan

1. 后端代码合并即生效，无需数据库迁移、无需 `.env` 变更。
2. 部署后下一个 `daily_chat_analysis_report` 周期自动走新链路。
3. 历史报告数据不变（本变更不涉及表结构）。
4. **回滚策略**：纯代码改动，回滚 MR 即可恢复原 function_calling 链路（但原链路在 `deepseek-v4-flash` 上不可用，回滚无意义；如真需回滚，需同时切回非 thinking 模型）。

## Open Questions

1. ~~DeepSeek json_mode 是否需要在 prompt 中显式出现 "json" 字样才会生效？~~ **已冒烟验证（2026-08-12）**：注入的 schema 文本已含 "JSON Schema" / "JSON 对象" 字样，DeepSeek json_mode 直接接受，无需额外措辞调整。
2. `ValidationError` 摘要截断长度 500 字是否足够覆盖 DeepSeek 输出常见错误？ **暂保留 500**：冒烟中 json_mode 路径稳定直通，未触发兜底/纠错；500 字为合理保守值，未来若线上观测到纠错重试仍频繁失败再调。

## 冒烟验证结果（2026-08-12）

真实 DeepSeek API 上对 `_invoke_json(IntentClassificationResult)` 跑两组冒烟（脚本 `scripts/smoke_invoke_json.py`）：

| 模型 | 用时 | 结果 | 是否触发 thinking 400 | 是否走兜底 |
|---|---|---|---|---|
| `deepseek-chat` | 4.08s / 2.95s / 3.45s（3 次） | ✅ 4 条意图分类正确 | 否 | 否 |
| `deepseek-v4-flash` | 5.58s | ✅ 4 条意图分类正确 | **否（根因修复生效）** | 否 |

观察：
- 两个模型均直接走通 json_mode 第 1 层，未降级到 plain ainvoke，未触发二次纠错。
- `LLMClient.with_request_timeout(130)` 按预期构造了独立于默认 120s 的单例（日志中 `创建 LLMClient 实例: ..., request_timeout=120` + `..., request_timeout=130` 各一条）。
