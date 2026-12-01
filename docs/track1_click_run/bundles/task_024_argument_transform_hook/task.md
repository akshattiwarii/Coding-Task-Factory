# Add a transform hook to Argument for post-processing

- **Task ID**: `task_024_argument_transform_hook`
- **Type**: `add_feature`
- **Domain Entity**: `argument`
- **Difficulty**: `hard`

## Requirements

- **R1**: Add a `transform` parameter to the `Argument.__init__` method that accepts a callable with the signature `(Context, Any) -> Any`.
  - *Acceptance*: The `Argument` class accepts a new optional `transform` keyword argument.
- **R2**: Override the `process_value` method in the `Argument` class to invoke the `transform` callable on the value returned by the base `Parameter.process_value` implementation.
  - *Acceptance*: The command callback receives the value returned by the `transform` function instead of the raw parsed value, provided a `transform` callable was supplied.

## Acceptance Criteria

- The `transform` hook is executed after type conversion and before the value is passed to the command callback.
- The `transform` hook receives the current `Context` and the processed value as arguments.
- Existing `Argument` instances without a `transform` parameter continue to function as expected.

## Files Likely Touched

- `src/click/core.py`

## Constraints

- Must maintain backwards compatibility with existing `Argument` initialization.
- The `transform` logic must be contained within the `Argument` class to avoid cross-module dependencies.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_argument_transform_backwards_compatibility, test_argument_transform_basic, test_argument_transform_error_handling, test_argument_transform_manual_instantiation, test_argument_transform_receives_context, test_argument_transform_with_type_conversion | YES |
| R2 | test_argument_transform_backwards_compatibility, test_argument_transform_basic, test_argument_transform_error_handling, test_argument_transform_manual_instantiation, test_argument_transform_receives_context, test_argument_transform_with_type_conversion | YES |
