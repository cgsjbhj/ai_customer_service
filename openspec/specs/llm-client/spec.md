# LLM Client

LLM 客户端单例规范 — 定义 `LLMClient` 的构造、重试、超时和工厂函数行为。

### Requirement: LLMClient singleton by base_url and model
`LLMClient` SHALL use `__new__` to deduplicate instances by `(base_url, model)` tuple. The same combination of API endpoint and model name MUST return a single shared instance per process.

#### Scenario: Same config returns same instance
- **WHEN** `LLMClient(base_url="https://api.deepseek.com", model="deepseek-v4-flash")` is called twice
- **THEN** both calls return the identical object reference

#### Scenario: Different model returns different instance
- **WHEN** `LLMClient` is instantiated with `model="deepseek-v4-flash"` and then with `model="gpt-4o"`
- **THEN** two distinct instances are created

### Requirement: Lazy initialization with thread-safe double-check
`LLMClient.__init__` SHALL only store configuration parameters. The actual `ChatOpenAI` client MUST NOT be created until the first call to `ainvoke()` or an explicit initialization method. Double-check locking via `asyncio.Lock` SHALL prevent concurrent duplicate initialization.

#### Scenario: Client created lazily on first call
- **WHEN** `LLMClient` is instantiated but `ainvoke` is never called
- **THEN** no HTTP request is made to the LLM API

#### Scenario: Concurrent first calls initialize once
- **WHEN** multiple coroutines call `ainvoke()` concurrently on a newly created instance
- **THEN** `ChatOpenAI` is constructed exactly once

### Requirement: Automatic retry via SDK max_retries
The underlying `ChatOpenAI` instance SHALL be configured with `max_retries=2`, delegating retry to the OpenAI SDK. The SDK SHALL automatically retry on `APITimeoutError`, `APIConnectionError`, and HTTP status codes 408/409/429/5xx. All callers (both `get_llm().ainvoke()` and `LLMClient.ainvoke()`) SHALL benefit from this unified retry behavior.

#### Scenario: Timeout retried by SDK and succeeds
- **WHEN** the first HTTP request raises `APITimeoutError` and the SDK retry succeeds
- **THEN** the result is returned without the caller seeing the transient error

#### Scenario: Max retries exhausted by SDK
- **WHEN** all SDK-level retry attempts raise `APITimeoutError`
- **THEN** the last `APITimeoutError` is raised to the caller

#### Scenario: Non-recoverable error not retried
- **WHEN** the API returns HTTP 400 (Bad Request)
- **THEN** the error is raised immediately without SDK retry

### Requirement: Configurable request timeout
`LLMClient` SHALL accept a `request_timeout` parameter (default from `settings.LLM_REQUEST_TIMEOUT`) passed directly to `ChatOpenAI` at construction time. The default value SHALL be 120 seconds. The `request_timeout` SHALL be part of the singleton key `(base_url, model, request_timeout)` so that callers needing a different timeout get a distinct `ChatOpenAI` instance. Callers MUST NOT override `request_timeout` via `ChatOpenAI.bind(request_timeout=...)` because that kwarg is not a stable bind target across langchain-openai versions.

A new method `with_request_timeout(seconds: int) -> LLMClient` SHALL return a (possibly new) `LLMClient` instance configured with the given timeout, sharing the same `base_url` / `model` / `api_key`. This is the only supported way to obtain a per-call-timeout LLM handle.

#### Scenario: Default timeout applied at construction
- **WHEN** `LLMClient` is constructed without `request_timeout`
- **THEN** the underlying `ChatOpenAI` is built with `request_timeout=settings.LLM_REQUEST_TIMEOUT` (default 120s)

#### Scenario: with_request_timeout returns dedicated instance
- **WHEN** `client.with_request_timeout(130)` is called on an existing client whose timeout is 120
- **THEN** the returned `LLMClient` instance has `request_timeout=130` and a distinct `ChatOpenAI` is built for it

#### Scenario: bind(request_timeout=...) is forbidden
- **WHEN** any code attempts `get_llm().bind(request_timeout=N)`
- **THEN** the codebase's lint/review rejects it; the supported path is `get_llm_client().with_request_timeout(N).get_client()` or equivalent

#### Scenario: Request exceeds timeout
- **WHEN** the LLM API does not respond within the configured timeout
- **THEN** `APITimeoutError` is raised after the timeout duration

### Requirement: Backward-compatible get_llm() factory
The module-level `get_llm()` function in `app/agents/llm.py` SHALL continue to return a `ChatOpenAI` instance with the same interface as before. The returned instance SHALL be obtained from `LLMClient` internally.

#### Scenario: Existing callers work without changes
- **WHEN** `get_llm().ainvoke(messages)` is called from any existing service
- **THEN** the call succeeds with retry and timeout support from `LLMClient`

### Requirement: Module-level factory function get_llm_client()
A module-level `get_llm_client()` function in `app/core/llm_client.py` SHALL return the `LLMClient` singleton instance, analogous to `get_redis_client()` in `app/core/redis.py`.

#### Scenario: Direct LLMClient usage
- **WHEN** `client = await get_llm_client()` is called
- **THEN** an `LLMClient` instance is returned with retry and timeout configured
