## 1. LLM Response Budget

- [ ] 1.1 Add `LLM_MAX_TOKENS` setting (default 8192) to `backend/app/core/config.py`.
- [ ] 1.2 Pass `max_tokens=settings.LLM_MAX_TOKENS` to `ChatOpenAI(...)` in `backend/app/agents/llm.py`.

## 2. Structured-Output Boundary

- [ ] 2.1 In `_invoke_json`, replace `model_validate_json(content)` with `get_llm().with_structured_output(payload_model).ainvoke([...])`.
- [ ] 2.2 Add a defensive text fallback: if the response is a `str`, strip a single outer Markdown code fence and validate via `model_validate_json` so a provider tool-calling regression still surfaces a Pydantic error instead of crashing.
- [ ] 2.3 Reuse the bound structured-output runnable across calls (build lazily and cache per model on the service instance).

## 3. map_reduce Document Chain

- [ ] 3.1 Introduce a helper that splits a transcript via `RecursiveCharacterTextSplitter` (separators `["\n\n", "\n"]`, `chunk_size = MAX_TRANSCRIPT_CHARS`, `chunk_overlap = 0`).
- [ ] 3.2 `map` step: invoke the structured-output runnable on each chunk with bounded `asyncio` concurrency.
- [ ] 3.3 `reduce` step: concatenate the configured `list_field` across chunk results; run `_filter_evidence` against the union of valid msgids; keep existing `_consolidate_topics` for the demand dimension.
- [ ] 3.4 Refactor `_run_dimension`, `_analyze_demand`, `_analyze_segmentation`, and `_classify_message_intents` to use the new map_reduce helper.

## 4. Verification

- [ ] 4.1 Add unit tests for: structured-output happy path; fenced-text fallback; malformed-output rejection; multi-chunk map_reduce merge; cross-chunk topic consolidation.
- [ ] 4.2 Run the backend test suite and verify all tests pass with coverage ≥ 70%.
