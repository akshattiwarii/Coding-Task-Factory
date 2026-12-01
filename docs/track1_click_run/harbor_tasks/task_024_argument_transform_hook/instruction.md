# Add a transform hook to Argument for post-processing

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a `transform` parameter to the `Argument.__init__` method that accepts a callable with the signature `(Context, Any) -> Any`.
  - *Acceptance Criterion*: The `Argument` class accepts a new optional `transform` keyword argument.
- **R2**: Override the `process_value` method in the `Argument` class to invoke the `transform` callable on the value returned by the base `Parameter.process_value` implementation.
  - *Acceptance Criterion*: The command callback receives the value returned by the `transform` function instead of the raw parsed value, provided a `transform` callable was supplied.

## Acceptance Criteria

- The `transform` hook is executed after type conversion and before the value is passed to the command callback.
- The `transform` hook receives the current `Context` and the processed value as arguments.
- Existing `Argument` instances without a `transform` parameter continue to function as expected.

## Scope & Relevant Files

- `src/click/core.py`

## Constraints

- Must maintain backwards compatibility with existing `Argument` initialization.
- The `transform` logic must be contained within the `Argument` class to avoid cross-module dependencies.
