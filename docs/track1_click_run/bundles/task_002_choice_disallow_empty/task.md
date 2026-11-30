# Add disallow_empty validation to Choice parameter type

- **Task ID**: `task_002_choice_disallow_empty`
- **Type**: `add_validation`
- **Domain Entity**: `paramtype`
- **Difficulty**: `medium`

## Requirements

- **R1**: Add a `disallow_empty` boolean parameter to the `Choice.__init__` method, defaulting to `False`.
  - *Acceptance*: The `Choice` constructor accepts the new `disallow_empty` keyword argument without affecting existing functionality.
- **R2**: Update `Choice.convert` to check if `disallow_empty` is `True` and the input value is an empty string; if so, raise a `BadParameter` exception.
  - *Acceptance*: When `disallow_empty=True` is set, passing an empty string to the command line argument results in a `BadParameter` error instead of failing the choice lookup.

## Acceptance Criteria

- Choice type raises BadParameter when disallow_empty=True and input is an empty string.
- Existing Choice behavior remains unchanged when disallow_empty=False.

## Files Likely Touched

- `src/click/types.py`

## Constraints

- Must not break existing Choice behavior or normalization logic.
- Must use the standard `BadParameter` exception for validation failure.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_choice_disallow_empty_init | YES |
| R2 | test_choice_disallow_empty_false_behavior, test_choice_disallow_empty_false_with_empty_in_choices, test_choice_disallow_empty_validation, test_choice_disallow_empty_with_empty_in_choices | YES |
