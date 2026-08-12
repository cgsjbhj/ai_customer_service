## MODIFIED Requirements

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
