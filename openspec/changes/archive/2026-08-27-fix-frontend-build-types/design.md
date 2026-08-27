## Context

Production builds run strict TypeScript checks. Untyped table callback values and inferred mixed Naive UI select options violate those checks.

## Goals / Non-Goals

**Goals:** Restore successful strict production builds while preserving UI behavior.

**Non-Goals:** Change API contracts, business behavior, or component libraries.

## Decisions

Use existing frontend domain types for callback records and Naive UI exported option/value types for the boolean select. This preserves strict safety without casts to `any`.

## Risks / Trade-offs

- [Incorrect record type] → Use the type already returned by the view's API state.
