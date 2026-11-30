# Add a public depth property to Context

- **Task ID**: `task_001_add_context_depth_property`
- **Type**: `add_feature`
- **Domain Entity**: `context`
- **Difficulty**: `easy`

## Requirements

- **R1**: Add a public read-only property 'depth' to the Context class that returns the integer nesting level of the current context.
  - *Acceptance*: The property returns 0 for the root context and increments by 1 for each parent-child relationship in the context chain.

## Acceptance Criteria

- The 'depth' property is accessible on any Context instance.
- The value correctly reflects the number of parent contexts in the hierarchy.

## Files Likely Touched

- `src/click/core.py`

## Constraints

- Must not modify existing _depth internal logic or __enter__/__exit__ behavior.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_context_depth_property, test_context_depth_read_only, test_context_depth_with_cli_runner | YES |
