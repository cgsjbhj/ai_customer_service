# chat-analysis-llm-retry-tuning Specification

## Purpose
TBD - created by archiving change tune-llm-retry-escalating-timeout. Update Purpose after archive.

## Requirements

### Requirement: 递增式每次重试超时

`_invoke_with_retry` SHALL 对每次重试使用递增的壁钟超时：首次 60s、第一次重试 90s、第二次重试 120s，由 `asyncio.wait_for(coro_factory(), timeout=...)` 强制；超过 `LLM_PER_ATTEMPT_TIMEOUTS` 长度的重试取最后一项。底层 ChatOpenAI 客户端超时 SHALL 通过 `.bind(request_timeout=130)` 局部上调到 ≥ 最大重试超时，保证 wait_fork 是权威控制，且作用域仅限 chat_analysis_report 的 LLM 调用，MUST NOT 影响其它 LLM 调用方（客服对话等）。

#### Scenario: 慢请求在重试中成功

- **WHEN** 某分块首次调用在 60s 超时（wait_for 触发），重试 1 在第 80s 收到结果
- **THEN** 重试 1 成功返回（90s 窗口内），不进入重试 2

#### Scenario: 重试超时序列

- **WHEN** 某调用连续 3 次都未在窗口内返回
- **THEN** 三次尝试的超时分别为 60s、90s、120s，最终上抛最后一次异常

#### Scenario: 不污染其它 LLM 调用

- **WHEN** 客服对话（customer_service agent）调用 `get_llm()`
- **THEN** 该客户端的 request_timeout 仍为全局 `LLM_REQUEST_TIMEOUT`（60s），未被本变更上调

### Requirement: 退避抖动

重试退避 SHALL 为 `LLM_RETRY_BACKOFF_BASE * (attempt + 1) + random.uniform(0, 0.5)`，`LLM_RETRY_BACKOFF_BASE` 取 1.0。MUST 保留 4xx（非 429）不可重试、其他异常可重试的现有行为。

#### Scenario: 退避含抖动

- **WHEN** attempt=0 失败
- **THEN** 下次重试前等待 `1.0 * 1 + random(0, 0.5) = 1.0~1.5s`

#### Scenario: 4xx 不重试

- **WHEN** 收到 400 BadRequest
- **THEN** 立即上抛，不进入退避/重试
