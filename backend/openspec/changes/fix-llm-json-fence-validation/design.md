## Context

`ChatAnalysisReportService._invoke_json` sends LLM output directly to `Pydantic.model_validate_json`, and the six analysis dimensions chunk by whole groups. Observed failures in production logs:

1. DeepSeek wraps a valid JSON object in a ```json Markdown fence despite prompt instructions → Pydantic rejects the first backtick.
2. DeepSeek truncates the response mid-string when `max_tokens` is exceeded (observed at column 2417 for `IntentClassificationResult`, line 8 col 29 for `DemandAnalysisResult`) because `llm.py` does not pass `max_tokens` to `ChatOpenAI` and a single large group's transcript can produce a multi-thousand-token response.
3. Chunking by whole group means a single busy group can blow the response budget even when the rest of the batch would fit.

`backend` already depends on `langchain-core 1.4.8`, `langchain-openai 1.3.3`, and `langchain-text-splitters` — the LCEL building blocks are available without adding new dependencies.

## Goals / Non-Goals

**Goals:**
- Eliminate JSON-parse failures at the source by using LangChain's `with_structured_output(PydanticModel)` so the provider emits schema-conformant JSON via tool-calling.
- Make each LLM call see a bounded transcript via `RecursiveCharacterTextSplitter` chunking so the response stays well under `max_tokens`.
- Adopt a uniform **map_reduce** document-chain pattern for the six analysis dimensions and intent classification.
- Preserve existing semantics: cross-chunk topic consolidation, `evidence_message_ids` filtering against valid msgids, scalar fields from first non-empty chunk.
- Keep Pydantic as the authority for schema validation on any text fallback.

**Non-Goals:**
- Use `stuff` / `refine` / `map_rerank` chain types — they do not fit evidence-collection (`refine` loses early evidence; `map_rerank` returns a single best answer).
- General-purpose JSON repair (third-party `json-repair`) — silently accepts invalid data.
- Change prompts, retry policy for non-JSON errors, report content, or public API contracts.

## Decisions

- **Structured output:** call `get_llm().with_structured_output(payload_model)` once and reuse the resulting `RunnableSequence` inside `_invoke_json`. This routes through OpenAI-compatible tool-calling, which DeepSeek documents as supported for `deepseek-chat`.
- **Fence normalization as fallback:** if structured output ever degrades to a string response (provider regression), `_invoke_json` strips a single outer ```json fence and falls back to `model_validate_json`. Pydantic remains the schema authority in this path.
- **Chunking:** replace per-group chunking with `RecursiveCharacterTextSplitter` (separators `["\n\n", "\n"]`, `chunk_size = MAX_TRANSCRIPT_CHARS`, `chunk_overlap = 0`) so a single large group is split across multiple chunks instead of producing one oversized response. Each chunk still carries `[msgid] ...` lines so `evidence_message_ids` validation continues to work.
- **map_reduce orchestration:** for each dimension, `map` = `asyncio.gather` over per-chunk `with_structured_output` calls (bounded concurrency to avoid rate-limit bursts); `reduce` = concatenate the configured `list_field` across chunks, then run existing `_consolidate_topics` for the demand dimension and `_filter_evidence` against the union of valid msgids.
- **Intent classification:** same pattern, splitting the customer-message text by separator; merged `items` feed the existing `acknowledgment`/`noise` filter.
- **`max_tokens`:** add `LLM_MAX_TOKENS` (default 8192) and pass it to `ChatOpenAI`. 8192 comfortably holds the largest expected `DemandAnalysisResult` for a single text-split chunk.
- **Failure handling:** if a chunk's structured-output call raises after fence fallback, the existing per-dimension try/except logs a warning and the chunk contributes no items — identical to today's behavior, just at finer granularity.

Alternatives considered:
- Prompt-only enforcement: rejected — current prompt already forbids Markdown, but model formatting is non-deterministic.
- Halving retry on `ValidationError`: redundant under structured output; subsumed by finer-grained `RecursiveCharacterTextSplitter` chunking.
- DeepSeek JSON mode (`response_format={'type':'json_object'}`): tool-calling mode used by `with_structured_output` is strictly more capable (it also enforces the schema, not just JSON syntax).
- Legacy `load_summarize_chain(chain_type="map_reduce")`: deprecated in LangChain 1.x; LCEL gives us the same pattern without coupling to a summarization-shaped API.
- `refine` / `map_rerank`: semantically wrong for evidence collection.

## Risks / Trade-offs

- [Provider tool-calling regression] → `_invoke_json` falls back to fence stripping + `model_validate_json`; existing failure logging remains in effect.
- [Chunk splits a topic across two chunks] → `_consolidate_topics` already de-duplicates by topic text across chunks.
- [More LLM calls per dimension] → bounded by `RecursiveCharacterTextSplitter` chunk count; concurrency capped to avoid DeepSeek rate-limit (default `MAX_TRANSCRIPT_CHARS = 24000` keeps most batches at 1–2 chunks).
- [Evidence msgids from split chunks] → `_filter_evidence` runs against the union of all chunk msgids after reduction, so cross-chunk references are still honored.
