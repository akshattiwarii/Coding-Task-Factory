# Add strict option name validation to BadOptionUsage

- **Task ID**: `task_010_bad_option_format_validation`
- **Type**: `add_validation`
- **Domain Entity**: `badoptionusage`
- **Difficulty**: `easy`

## Requirements

- **R1**: Add a 'strict' boolean parameter to the BadOptionUsage.__init__ method, defaulting to False.
  - *Acceptance*: The constructor signature is updated to accept 'strict: bool = False' as the final argument.
- **R2**: If 'strict' is True, validate that the provided 'option_name' starts with a valid CLI prefix ('-' or '--'). If the validation fails, raise a ValueError with the message 'Invalid option name format: {option_name}'.
  - *Acceptance*: BadOptionUsage('invalid', 'msg', strict=True) raises ValueError, while BadOptionUsage('--valid', 'msg', strict=True) proceeds normally.

## Acceptance Criteria

- BadOptionUsage enforces strict option prefix validation when the strict flag is enabled.
- Existing usage of BadOptionUsage remains unaffected by default.

## Files Likely Touched

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing positional arguments in __init__.
- Do not modify existing exception hierarchy or base class behavior.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_bad_option_usage_backwards_compatibility, test_bad_option_usage_strict_parameter_signature | YES |
| R2 | test_bad_option_usage_backwards_compatibility, test_bad_option_usage_strict_default_behavior, test_bad_option_usage_strict_validation_failure, test_bad_option_usage_strict_validation_success | YES |
