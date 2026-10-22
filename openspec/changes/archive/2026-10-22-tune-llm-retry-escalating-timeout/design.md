# 设计：LLM 重试递增超时

## Context

`_invoke_with_retry` 现状：固定退避 0.5s/1.0s，每次重试调用同一个 coro_factory，超时完全由底层 ChatOpenAI 客户端的 `request_timeout=settings.LLM_REQUEST_TIMEOUT`（=60s）决定。结果：
- LLM 慢但未死（如排队 100s 才返回）时，3 次尝试都在 60s 处超时 → 全失败、整块丢弃
- 50 协程并发时，同时失败 → 同时退避 0.5s → 同时再请求，形成对 DeepSeek 的脉冲冲击

## Goals / Non-Goals

**Goals:**
- 让重试有递增的成功窗口（慢请求也能在后续重试中拿到结果）
- 退避分散，避免并发重试同步化
- 改动只影响 chat_analysis_report，不污染其它 LLM 调用方

**Non-Goals:**
- 不改 `LLM_REQUEST_TIMEOUT` 全局值（用户刚调到 60，作为客服对话等场景的安全网）
- 不改 LLM_CONCURRENCY（用户已自行调整）
- 不引入断路器 / 限流中间件（YAGNI）

## Decisions

### D1：用 `asyncio.wait_for` 做权威超时，客户端 request_timeout 仅作安全网

`_invoke_with_retry` 包裹 `asyncio.wait_for(coro_factory(), timeout=LLM_PER_ATTEMPT_TIMEOUTS[N])`。同时在 `_invoke_json` 构造 llm 时 `.bind(request_timeout=130)`（=max(60,90,120)+10），保证客户端 HTTP 超时不会先于 wait_for 触发。这样：
- 单次重试的有效超时由 wait_for 控制（递增）
- 客户端 130s 永远不火（仅在 wait_for 失效时兜底）
- `.bind` 是 langchain 的运行时配置覆盖，作用域只到这次 `_invoke_json`，不影响客服对话等其它 get_llm() 调用方

### D2：退避公式加抖动

`backoff = LLM_RETRY_BACKOFF_BASE * (attempt + 1) + random.uniform(0, 0.5)`，BASE 从 0.5 → 1.0。在 50 协程同时失败时，抖动让重试请求在 0.5s 窗口内分散发出，避免对 DeepSeek 的瞬时脉冲。

### D3：超时序列硬编码为模块常量

`LLM_PER_ATTEMPT_TIMEOUTS = (60, 90, 120)`，与 `LLM_MAX_RETRIES=2` 对齐。attempt 超过长度时取最后一项。不做成 settings 配置——属于调优参数，频繁调整反而难追溯效果。

## Risks / Trade-offs

- [单次调用最坏耗时变长：60+90+120 + 退避 ≈ 273s] — 可接受：相比「3×60s 全失败、整块丢、还要重跑」更划算；且 50 并发下吞吐仍更高
- [.bind(request_timeout=130) 万一 langchain 版本不支持] — 已确认 langchain_openai ChatOpenAI 支持 .bind 透传 request_timeout；若不支持，wait_for 仍能控制超时（客户端 60s 先火，等于回退现状）
- [抖动让重试时间不可预测] — 日志已有 elapsed_seconds，可观测

## Migration Plan

直接上线，无数据迁移。下次 `process_date` 即生效。

## Open Questions

（无）
