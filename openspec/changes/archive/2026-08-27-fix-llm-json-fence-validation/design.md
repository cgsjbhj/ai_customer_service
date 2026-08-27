## Context

`ChatAnalysisReportService._invoke_json` sends LLM output directly to `Pydantic.model_validate_json`. DeepSeek can return a valid JSON object wrapped in a Markdown fence despite the prompt instructing it not to, which causes validation to reject the first backtick instead of evaluating the JSON payload.

## Goals / Non-Goals

**Goals:**
- Accept a single JSON payload returned either as plain text or within an optional `json`/`JSON` Markdown code fence.
- Continue to use Pydantic as the authoritative JSON syntax and schema validator after normalization.
- Cover accepted formats and malformed output with focused unit tests.

**Non-Goals:**
- Extract JSON from narrative prose, multiple fenced blocks, or arbitrary mixed LLM output.
- Relax result-schema validation, change prompts, retry policy, report content, or public API contracts.

## Decisions

- Normalize only an outer complete Markdown code fence, trimming surrounding whitespace and accepting an optional case-insensitive `json` language tag. This precisely supports the observed model behavior while avoiding a permissive parser that could mask invalid output.
- Keep `model_validate_json` as the sole parser and schema validator after normalization. This preserves existing Pydantic validation behavior for invalid JSON or structurally invalid reports.
- Implement the normalization at the service's existing LLM response boundary so every report dimension benefits without duplicating parsing logic.
- Add unit tests at that boundary using mocked LLM responses. Integration tests are unnecessary because no HTTP, database, or public API behavior changes.

Alternatives considered:
- Prompt-only enforcement: rejected because the current prompt is already explicit and model formatting remains non-deterministic.
- Regex extraction of the first JSON-looking substring: rejected because it could accept unintended prose/multiple payloads and conceal malformed output.
- A third-party Markdown parser: rejected as unnecessary dependency and complexity for one constrained response format.

## Risks / Trade-offs

- [Models prepend explanatory prose] → Normalization deliberately rejects this output; logs and existing failure handling expose the model-contract violation.
- [Fenced content remains malformed or mismatches the schema] → Pydantic continues to raise the existing `ValidationError`.
- [Fence syntax variants] → Support only standard triple-backtick fences with optional JSON tag, covered by tests.
