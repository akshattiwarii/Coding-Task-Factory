# Add suggested_usage support to BadOptionUsage

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Update the __init__ method of BadOptionUsage to accept an optional 'suggested_usage' string parameter.
  - *Acceptance Criterion*: The constructor signature becomes __init__(self, option_name: str, message: str, ctx: Context | None = None, suggested_usage: str | None = None).
- **R2**: Override the format_message method in BadOptionUsage to append the 'suggested_usage' string to the error message if it is provided.
  - *Acceptance Criterion*: When a suggested_usage is provided, the output of format_message includes the original message followed by the suggestion formatted as 'Did you mean: {suggested_usage}?'. If no suggestion is provided, the behavior remains unchanged.

## Acceptance Criteria

- BadOptionUsage instances can now carry a corrective hint for the user.
- The error message output clearly displays the suggestion when provided.

## Scope & Relevant Files

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing positional arguments in __init__.
