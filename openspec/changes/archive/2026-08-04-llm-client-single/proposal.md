## Why

当前 `get_llm()` 直接构造 `ChatOpenAI` 实例，无重试机制、超时仅 30 秒。运营分析任务（`daily_chat_analysis_report`）调用 DeepSeek API 处理大量群聊文本时频繁触发 `APITimeoutError`，导致分析维度静默丢失，报告质量下降。参考 `RedisClient` 的单例 + 装饰器重试模式，构建一个带自动重试的 `LLMClient`，解决超时问题并提高 LLM 调用可靠性。

## What Changes

- 新建 `app/core/llm_client.py`：实现 `LLMClient` 类（`__new__` 单例 + `_async_retry_decorator` 装饰器重试 + `ainvoke` 核心调用方法）
- 改造 `app/agents/llm.py:get_llm()`：改为调用 `LLMClient` 获取 `ChatOpenAI` 实例，保持向后兼容
- 调整 `app/core/config.py`：`LLM_REQUEST_TIMEOUT` 从 30 秒提升到 120 秒

## Capabilities

### New Capabilities
- `llm-client`: LLM 客户端单例，含自动重试（超时/连接/5xx），可配置超时与重试参数，对标 RedisClient 设计模式

### Modified Capabilities
<!-- None — existing specs unchanged -->

## Impact

| 维度 | 说明 |
|------|------|
| 受影响代码 | `app/core/llm_client.py`（新增）、`app/agents/llm.py`（改造）、`app/core/config.py`（超时调整） |
| 受影响调用方 | `app/services/chat_analysis_report.py`、`app/services/group_daily_chat_summary.py` — 通过 `get_llm()` 间接受益，代码无需改动 |
| 向后兼容 | `get_llm()` 保持返回值类型不变，所有现有调用方无感 |
| 依赖 | 无新依赖，复用现有 `langchain-openai` + `openai` SDK 的 `max_retries` |
