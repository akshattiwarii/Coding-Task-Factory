# Add suggested_usage support to BadOptionUsage

- **Task ID**: `task_010_bad_option_usage_suggestion`
- **Type**: `add_validation`
- **Domain Entity**: `badoptionusage`
- **Difficulty**: `easy`

## Requirements

- **R1**: Update the __init__ method of BadOptionUsage to accept an optional 'suggested_usage' string parameter.
  - *Acceptance*: The constructor signature becomes __init__(self, option_name: str, message: str, ctx: Context | None = None, suggested_usage: str | None = None).
- **R2**: Override the format_message method in BadOptionUsage to append the 'suggested_usage' string to the error message if it is provided.
  - *Acceptance*: When a suggested_usage is provided, the output of format_message includes the original message followed by the suggestion formatted as 'Did you mean: {suggested_usage}?'. If no suggestion is provided, the behavior remains unchanged.

## Acceptance Criteria

- BadOptionUsage instances can now carry a corrective hint for the user.
- The error message output clearly displays the suggestion when provided.

## Files Likely Touched

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing positional arguments in __init__.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_bad_option_usage_constructor_signature, test_bad_option_usage_in_cli, test_bad_option_usage_no_suggestion_in_cli | YES |
| R2 | test_bad_option_usage_format_message_with_suggestion, test_bad_option_usage_format_message_without_suggestion, test_bad_option_usage_in_cli, test_bad_option_usage_no_suggestion_in_cli | YES |
