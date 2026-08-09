## Why

Chat analysis report generation fails when DeepSeek returns either (a) a JSON payload wrapped in a Markdown code fence, or (b) a truncated/malformed JSON body that Pydantic cannot parse. Both failure modes are observed in `backend/logs/gm_customer_service_2026-08-05.log` for `IntentClassificationResult` (`chat_analysis_report.py:235`) and `DemandAnalysisResult` (`chat_analysis_report.py:266` / `_run_dimension`). The batch continues after each failure (intent filter skipped, dimension returned empty), producing incomplete reports and noisy validation tracebacks.

Root cause:
- `_invoke_json` feeds the raw LLM content straight into `Pydantic.model_validate_json`, so a single outer ```json fence is enough to reject an otherwise-valid payload.
- The LLM client (`backend/app/agents/llm.py`) does not set `max_tokens`, so DeepSeek uses its provider default; multi-group demand/intent responses with `evidence_message_ids` lists frequently exceed that ceiling and are clipped mid-string (e.g. column 2417 missing `,` or `]`).
- `_run_dimension` / `_analyze_demand` / `_analyze_segmentation` chunk by whole groups, so a single large group can produce a response that is too long to fit under the provider's default response budget.

## What Changes

- Adopt a **map_reduce document-chain pattern** (built on LCEL + `langchain_text_splitters.RecursiveCharacterTextSplitter`) so each LLM call sees a smaller transcript and returns a shorter, schema-conformant payload; the reduce step merges per-chunk `list_field` results and consolidates cross-chunk topics.
- Switch the LLM boundary from `model_validate_json` to LangChain's **`with_structured_output(PydanticModel)`**, which makes the provider return schema-conformant JSON via OpenAI-compatible tool-calling — directly eliminating fence/truncation/unescaped-quote JSON failures.
- Keep **fence normalization** as a defensive fallback for the degenerate case where structured output degrades to plain text on some provider.
- Set an explicit `max_tokens` (`LLM_MAX_TOKENS`, default 8192) on the chat-analysis LLM client so the response budget matches schema size.
- Cover happy path, fenced fallback, malformed-output rejection, and cross-chunk merge with focused unit tests.

## Capabilities

### New Capabilities
- `chat-analysis-llm-json-parsing`: Parse supported JSON-formatted LLM responses reliably before chat analysis schema validation, and orchestrate multi-chunk analysis via a map_reduce document chain so individual responses stay within the provider's response budget.

### Modified Capabilities

## Impact

- `backend/app/core/config.py` — new `LLM_MAX_TOKENS` setting.
- `backend/app/agents/llm.py` — `ChatOpenAI(...)` receives `max_tokens`.
- `backend/app/services/chat_analysis_report.py` — `_invoke_json` switches to `with_structured_output` with fence fallback; `_run_dimension` / `_analyze_demand` / `_analyze_segmentation` / `_classify_message_intents` orchestrate via `RecursiveCharacterTextSplitter` chunks and reduce per-chunk `list_field` results.
- Chat analysis report unit tests under `backend/tests/unit/`.
- No API contract, database schema, or runtime dependency changes (uses already-installed `langchain-core`, `langchain-openai`, `langchain-text-splitters`).
