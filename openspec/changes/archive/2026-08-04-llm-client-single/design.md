## Context

当前 `app/agents/llm.py:get_llm()` 每次调用直接 `ChatOpenAI(...)` 构造新实例，无自动重试。`app/core/config.py` 中 `LLM_REQUEST_TIMEOUT=30` 秒。运营分析（`chat_analysis_report.py`）在 `_run_dimension` 中对 DeepSeek API 发起单次调用，超时异常被捕获后该 chunk 静默丢失，分析维度不完整。

现有同类设计参考：`app/core/redis.py:RedisClient` — `__new__` 单例 + `_async_reconnect_decorator` 装饰器自动重试 + 模块级工厂函数 `get_redis_client()`。

## Goals / Non-Goals

**Goals:**
- 构建 `LLMClient` 类，对标 `RedisClient` 的单例 + 装饰器重试模式
- 对可恢复错误（`APITimeoutError`、`APIConnectionError`、5xx）自动重试
- 将超时从 30s 提升到 120s，适配 DeepSeek 处理大批量聊天文本的场景
- `get_llm()` 保持向后兼容，所有现有调用方无需改动

**Non-Goals:**
- 不修改 `chat_analysis_report.py` / `group_daily_chat_summary.py` 的调用逻辑
- 不引入新的第三方依赖
- 不做并发调用优化（如将 7 个 LLM 维度分析改为 `asyncio.gather`）

## Decisions

### Decision 1: 采用单例模式（`__new__` 双重检查）

**选择**：`__new__(base_url, model)` 按 `(base_url, model)` 元组去重，`threading.Lock` 双重检查。

**理由**：与 `RedisClient` 模式一致，团队熟悉；避免重复创建 `ChatOpenAI` 实例（初始化时有一次 API 兼容性探测请求）。如果未来需要多个 model 共存（如不同任务用不同模型），`(base_url, model)` 作为 key 天然支持。

**替代方案**：模块级 `@lru_cache` 工厂函数。更简单但 key 粒度不如显式 `__new__` 可控，且缺少 `RedisClient` 的一致性。

### Decision 2: 装饰器实现重试（`_async_retry_decorator`）

**选择**：参照 `_async_reconnect_decorator`，写 `_async_retry_decorator` 包裹 `ainvoke`。

**重试目标**：
- `openai.APITimeoutError` — 请求超时
- `openai.APIConnectionError` — 连接失败
- `openai.APIStatusError` 且 `status_code >= 500` — 服务端错误

**参数**：`retry_times=2`，`retry_interval=2`（指数退避由 openai SDK 的 `max_retries` 内部处理，装饰器层做粗粒度重试）。

**理由**：装饰器模式与 `RedisClient` 一致，代码风格统一。重试次数不宜过多（`2` 次 + 首次 = 3 次尝试），避免在定时任务中长时间霸占 worker。

**替代方案**：仅依赖 openai SDK 的 `max_retries`。SDK 内置重试已处理超时和连接错误，但不会对 5xx 做重试，且对 `langchain-openai` 中间层的某些异常覆盖不全。加装饰器作为兜底。

### Decision 3: 超时 30s → 120s

**选择**：`LLM_REQUEST_TIMEOUT` 从 30 改为 120（`config.py` 默认值）。

**理由**：DeepSeek 处理运营分析 prompt（含大量群聊文本）的正常响应时间通常在 30-90 秒。120s 覆盖大部分正常场景，配合 `retry_times=2` 最坏 360s 后最终失败，不会无限 hang。

## Risks / Trade-offs

- **[风险] 单例 key=(base_url, model)，多 model 场景会创建多个实例** → 当前只有 deepseek-v4-flash，单 model 无影响；多 model 时每个 model 一个实例是预期行为。
- **[风险] 重试可能加剧 DeepSeek 服务端压力** → `retry_times=2` 保守，且 `retry_interval=2` 间隔降低瞬时并发。
- **[风险] 120s 超时在极端慢的请求下可能仍不够** → 如果日志中出现 120s 超时增多，可在后续迭代中改为按调用场景配置不同超时（如 `_invoke_json` 传参覆盖）。
