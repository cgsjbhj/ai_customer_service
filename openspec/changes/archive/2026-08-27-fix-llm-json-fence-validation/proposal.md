## Why

Chat analysis report generation fails to parse otherwise valid LLM results when the model wraps its JSON object in a Markdown code fence. The batch task continues after these failures, producing incomplete analysis data and excessively noisy validation tracebacks.

## What Changes

- Normalize LLM responses that contain a single JSON Markdown code fence before validating them with the expected Pydantic schema.
- Preserve validation failures for malformed, non-JSON, or schema-incompatible output.
- Add regression coverage for plain JSON and fenced JSON LLM responses.

## Capabilities

### New Capabilities
- `chat-analysis-llm-json-parsing`: Parse supported JSON-formatted LLM responses reliably before chat analysis schema validation.

### Modified Capabilities

## Impact

- `backend/app/services/chat_analysis_report.py` LLM JSON parsing path.
- Chat analysis report unit tests under `backend/tests/unit/`.
- No API contract, database schema, or dependency changes.
