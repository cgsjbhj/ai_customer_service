## ADDED Requirements

### Requirement: Normalize fenced LLM JSON responses
The chat analysis report service SHALL remove a single outer Markdown code fence from an LLM response before Pydantic JSON validation when that fence has no language tag or has a case-insensitive `json` language tag.

#### Scenario: Parse a plain JSON response
- **WHEN** an LLM returns a schema-valid JSON object without a code fence
- **THEN** the service SHALL validate and return the corresponding Pydantic result

#### Scenario: Parse a fenced JSON response
- **WHEN** an LLM returns a schema-valid JSON object enclosed by a triple-backtick `json` code fence
- **THEN** the service SHALL remove the fence and validate the enclosed JSON

#### Scenario: Reject malformed normalized content
- **WHEN** an LLM response remains invalid JSON or fails the expected Pydantic schema after optional fence removal
- **THEN** the service SHALL raise the Pydantic validation error
