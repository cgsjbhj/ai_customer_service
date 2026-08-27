## 1. Response Normalization

- [x] 1.1 Normalize a complete outer JSON Markdown code fence at the chat-analysis LLM response boundary before Pydantic validation.
- [x] 1.2 Preserve existing Pydantic validation behavior for malformed and schema-incompatible responses.

## 2. Verification

- [x] 2.1 Add unit tests for plain JSON, fenced JSON, and invalid LLM response content.
- [x] 2.2 Run the backend test suite and verify all tests pass.
