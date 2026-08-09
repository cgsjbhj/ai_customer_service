## ADDED Requirements

### Requirement: Bound chat-analysis LLM response length
The chat analysis report service SHALL invoke the LLM with an explicit `max_tokens` budget sourced from the `LLM_MAX_TOKENS` setting so multi-group structured responses are not clipped by the provider default.

#### Scenario: Default response budget
- **WHEN** the application starts without an explicit `LLM_MAX_TOKENS` override
- **THEN** the LLM client SHALL apply a default `max_tokens` of 8192

#### Scenario: Override response budget
- **WHEN** the operator sets `LLM_MAX_TOKENS` in the active environment
- **THEN** the LLM client SHALL apply that value as the response `max_tokens`

### Requirement: Use structured LLM output for chat analysis
The chat analysis report service SHALL obtain Pydantic-validated results from the LLM via LangChain's `with_structured_output` so the provider returns schema-conformant JSON through OpenAI-compatible tool-calling.

#### Scenario: Provider returns structured output
- **WHEN** the provider honors the tool-calling contract
- **THEN** the service SHALL return the corresponding Pydantic result without any manual JSON parsing

#### Scenario: Provider regresses to text output
- **WHEN** the provider returns a `str` response instead of invoking the tool
- **THEN** the service SHALL strip a single outer Markdown code fence (no language tag or case-insensitive `json` tag) and validate the result with `model_validate_json`
- **AND IF** the text remains invalid JSON or schema-incompatible, the service SHALL raise the Pydantic validation error

### Requirement: Orchestrate multi-chunk analysis as map_reduce
For each analysis dimension, the chat analysis report service SHALL split the transcript via `RecursiveCharacterTextSplitter`, map each chunk through the structured-output LLM call, and reduce the per-chunk `list_field` results into a single merged payload.

#### Scenario: Single chunk fits the budget
- **WHEN** the transcript fits within `MAX_TRANSCRIPT_CHARS`
- **THEN** the service SHALL produce exactly one map call and return its result unchanged

#### Scenario: Multiple chunks are required
- **WHEN** the transcript exceeds `MAX_TRANSCRIPT_CHARS`
- **THEN** the service SHALL invoke the structured-output LLM call once per chunk with bounded concurrency
- **AND** concatenate the configured `list_field` across all chunk results
- **AND** run cross-chunk topic consolidation for the demand dimension

#### Scenario: Per-chunk failure isolates the failure
- **WHEN** a single chunk's structured-output call fails after the text fallback
- **THEN** the service SHALL log a warning and exclude that chunk's contribution without aborting the other chunks
