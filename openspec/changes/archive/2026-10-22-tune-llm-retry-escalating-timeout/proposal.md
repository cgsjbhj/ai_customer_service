# LLM 重试：递增超时 + 退避抖动

## Why

聊天分析报告在 LLM 慢但未宕机（如 DeepSeek 排队 100-280s）时，三次重试都用相同的 60s 超时 → 都在相同超时下失败 → 单次调用浪费 180s 还可能整块丢弃。50 协程并发还会让重试同时触发，产生雷鸣群效应。

## What Changes

- `_invoke_with_retry` 每次重试递增壁钟超时：首次 60s → 重试 1: 90s → 重试 2: 120s（用 `asyncio.wait_for` 控制）
- `_invoke_json` 调用 LLM 时 `.bind(request_timeout=130)` 作为底层安全网（仅作用于 chat_analysis_report，不影响客服对话等其它 LLM 调用），保证 wait_for 是权威控制
- 退避加抖动：`backoff = LLM_RETRY_BACKOFF_BASE * (attempt+1) + random.uniform(0, 0.5)`，base 从 0.5 提到 1.0，避免 50 并发同时重试雪崩
- 新增模块常量 `LLM_PER_ATTEMPT_TIMEOUTS=(60, 90, 120)`；保留 `LLM_MAX_RETRIES=2`、`LLM_CONCURRENCY`（用户已自行调到 50）

## Capabilities

### New Capabilities

- `chat-analysis-llm-retry-tuning`: 聊天分析报告 LLM 调用的重试超时与退避策略

### Modified Capabilities

（无）

## Impact

- 后端 `app/services/chat_analysis_report.py`：常量与 `_invoke_with_retry` / `_invoke_json` 调整
- 无 DB / API 契约 / 前端变更
- 不影响其它 LLM 调用方（customer_service 等）的超时行为
- 测试：补单测验证递增超时与抖动退避
