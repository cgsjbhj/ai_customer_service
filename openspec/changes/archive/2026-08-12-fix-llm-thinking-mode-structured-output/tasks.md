## 1. LLMClient 超时 API 清理

- [x] 1.1 修改 `backend/app/core/llm_client.py`：`LLMClient._instances` 单例 key 由 `(base_url, model)` 扩展为 `(base_url, model, request_timeout)`
- [x] 1.2 在 `LLMClient` 新增方法 `with_request_timeout(seconds: int) -> LLMClient`，返回按新 timeout 解析出的单例（共享 base_url/model/api_key）
- [x] 1.3 校验 `__new__` / `__init__` 对 `request_timeout` 维度的去重逻辑，新增/调整对应单元测试
- [x] 1.4 在 `app/agents/llm.py` 的 `get_llm()` 注释/文档字符串中显式说明：超时覆盖走 `get_llm_client().with_request_timeout(N).get_client()`，禁止 `.bind(request_timeout=...)`

## 2. _invoke_json 第一层切到 json_mode

- [x] 2.1 在 `backend/app/services/chat_analysis_report.py` 的 `_invoke_json` 中把 `with_structured_output(payload_model, method="function_calling")` 改为 `method="json_mode"`
- [x] 2.2 在 `_invoke_json` 中调用 `payload_model.model_json_schema()` 生成 schema 文本，封装私有辅助方法 `_build_json_mode_system_prompt(system_prompt, payload_model)` 拼接强约束中文指令
- [x] 2.3 修改 messages 构造，使其使用上一步生成的 system prompt（json_mode 路径专用），保证 plain ainvoke 兜底路径仍可复用同一 system prompt
- [x] 2.4 删除 `_invoke_json` 中的 `get_llm().bind(request_timeout=LLM_CLIENT_SAFETY_TIMEOUT)`，改为 `llm = get_llm_client().with_request_timeout(LLM_CLIENT_SAFETY_TIMEOUT).get_client()`
- [x] 2.5 保留 `_strip_code_fence` 归一化逻辑作为 plain ainvoke 兜底的预处理

## 3. 第 2 层兜底 + 二次纠错重试

- [x] 3.1 在 `ChatAnalysisReportService` 新增私有方法 `_corrective_reinvoke(llm, messages, payload_model, validation_error)`，把 `ValidationError` 摘要（前 500 字）追加到原 HumanMessage 后构造新 messages 列表，调用 `_invoke_with_retry(lambda: llm.ainvoke(new_messages))` 1 次
- [x] 3.2 在 `_invoke_json` 第 2 层兜底中，Pydantic 校验失败时调用 `_corrective_reinvoke`，对其返回内容再走 `_strip_code_fence + model_validate_json`，仍失败则抛最后一次异常
- [x] 3.3 确保 `_invoke_with_retry` 内的瞬态错误重试与二次纠错重试不叠加（纠错重试本身仅触发 1 次，内部仍享受 `_invoke_with_retry` 退避）
- [x] 3.4 校正日志：plain ainvoke 兜底失败 + 触发纠错重试 + 纠错结果，分别使用 WARNING/INFO 级别记录（`payload_model` 名、内容前 200 字、纠错是否成功）

## 4. 单元测试

- [x] 4.1 新增 `backend/tests/unit/test_chat_analysis_report_invoke_json.py`，覆盖：(a) json_mode 成功返回 payload_model；(b) json_mode 抛错→plain ainvoke 成功；(c) plain ainvoke Pydantic 失败→纠错成功；(d) 纠错仍失败→抛出；(e) messages 中 SystemMessage 含 JSON Schema 文本
- [x] 4.2 mock `_invoke_with_retry` 验证"瞬态重试 × 纠错重试不叠加"边界条件
- [x] 4.3 扩充 `backend/tests/unit/test_llm_client.py` 覆盖 `with_request_timeout`：相同 timeout 返回同一实例、不同 timeout 返回不同实例、底层 `ChatOpenAI.request_timeout` 与配置一致
- [x] 4.4 跑 `cd backend && .venv/bin/python -m pytest tests/unit/test_chat_analysis_report_invoke_json.py tests/unit/test_llm_client.py -v` 全绿
- [x] 4.5 跑 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 验证全量 + 覆盖率达标

## 5. 冒烟验证（真实 API）

- [x] 5.1 编写一次性脚本（或复用 `scripts/rerun_task.py`）针对单个群单 chunk 触发 `_invoke_json(IntentClassificationResult)`，验证：(a) 不再出现 `Thinking mode does not support this tool_choice`；(b) DeepSeek json_mode 行为是否符合 OpenAI "prompt 必须包含 json 字样" 约定，必要时调整 system prompt 措辞
- [x] 5.2 若冒烟发现 `ValidationError` 摘要 500 字不足以让模型纠错，按观测数据调整截断长度常量

## 6. 文档与归档

- [x] 6.1 更新 `backend/app/services/chat_analysis_report.py` 模块顶部 docstring 与 `_invoke_json` docstring，反映 json_mode + 二次纠错链路
- [x] 6.2 运行 `openspec validate fix-llm-thinking-mode-structured-output --strict` 通过
- [ ] 6.3 实现完成后运行 `/opsx:archive` 归档

## 7. P0 补丁：确定性输出错误不重试 + 意图分类切小块

> 触发原因：线上冒烟发现 DeepSeek json_mode 在长输出（100+ 条意图）时偶发漏闭合引号导致 `OutputParserException`，而 `_invoke_with_retry` 把它当瞬态错误重试 3 次（同 prompt 必复现），且意图分类 chunk 过大（12000 字符）。

- [x] 7.1 在 `chat_analysis_report.py` 模块级定义不可重试的输出异常元组（`OutputParserException` / `pydantic.ValidationError` / `json.JSONDecodeError`）
- [x] 7.2 修改 `_invoke_with_retry`：在 `except Exception` 之前显式捕获该元组，立即 raise 不重试
- [x] 7.3 新增常量 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK = 50`
- [x] 7.4 新增 `_pack_customer_messages_for_intent(groups)` 方法：按消息条数打包 chunk（每块 ≤ 50 条），chunk 跨群时在新块开头补群头；替换 `_classify_message_intents` 内 `_split_transcript(text)` 的字符切分路径
- [x] 7.5 单测：`_invoke_with_retry` 收到 `OutputParserException` 不重试直接抛；`_pack_customer_messages_for_intent` 单 chunk 不超过上限、跨群 chunk 头部正确、空输入返回空列表
- [x] 7.6 跑 `tests/unit/test_chat_analysis_report_invoke_json.py` + `test_chat_analysis_report_service.py` + 新增切片测试，全绿
