# Add a public depth property to Context

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a public read-only property 'depth' to the Context class that returns the integer nesting level of the current context.
  - *Acceptance Criterion*: The property returns 0 for the root context and increments by 1 for each parent-child relationship in the context chain.

## Acceptance Criteria

- The 'depth' property is accessible on any Context instance.
- The value correctly reflects the number of parent contexts in the hierarchy.

## Scope & Relevant Files

- `src/click/core.py`

## Constraints

- Must not modify existing _depth internal logic or __enter__/__exit__ behavior.
