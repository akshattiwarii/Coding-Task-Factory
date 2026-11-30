# Add custom formatting callback to BadParameter

- **Task ID**: `task_011_badparameter_custom_formatter`
- **Type**: `add_feature`
- **Domain Entity**: `badparameter`
- **Difficulty**: `medium`

## Requirements

- **R1**: Add an optional `format_func` parameter to the `BadParameter.__init__` method, accepting a callable that takes (param_hint: str, message: str) and returns a formatted string.
  - *Acceptance*: The `BadParameter` instance stores the `format_func` and uses it within `format_message` if provided, overriding the default string interpolation.
- **R2**: Ensure `BadParameter.format_message` falls back to the default formatting logic if `format_func` is None.
  - *Acceptance*: Existing code raising `BadParameter` without a `format_func` continues to produce identical output to previous versions.

## Acceptance Criteria

- Users can inject custom error message logic into `BadParameter` without subclassing.
- The `format_message` method correctly prioritizes the custom `format_func` over the internal default template.

## Files Likely Touched

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing `BadParameter` constructor signatures.
- Do not modify the `UsageError` or `ClickException` base classes.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_badparameter_constructor_signature, test_badparameter_custom_formatter, test_badparameter_custom_formatter_with_param, test_badparameter_integration | YES |
| R2 | test_badparameter_default_formatter, test_badparameter_integration, test_badparameter_no_hint_default | YES |
