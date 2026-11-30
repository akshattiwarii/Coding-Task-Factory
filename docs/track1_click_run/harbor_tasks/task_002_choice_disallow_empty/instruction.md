# Add disallow_empty validation to Choice parameter type

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a `disallow_empty` boolean parameter to the `Choice.__init__` method, defaulting to `False`.
  - *Acceptance Criterion*: The `Choice` constructor accepts the new `disallow_empty` keyword argument without affecting existing functionality.
- **R2**: Update `Choice.convert` to check if `disallow_empty` is `True` and the input value is an empty string; if so, raise a `BadParameter` exception.
  - *Acceptance Criterion*: When `disallow_empty=True` is set, passing an empty string to the command line argument results in a `BadParameter` error instead of failing the choice lookup.

## Acceptance Criteria

- Choice type raises BadParameter when disallow_empty=True and input is an empty string.
- Existing Choice behavior remains unchanged when disallow_empty=False.

## Scope & Relevant Files

- `src/click/types.py`

## Constraints

- Must not break existing Choice behavior or normalization logic.
- Must use the standard `BadParameter` exception for validation failure.
