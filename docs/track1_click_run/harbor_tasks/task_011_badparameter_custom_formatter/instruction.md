# Add custom formatting callback to BadParameter

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add an optional `format_func` parameter to the `BadParameter.__init__` method, accepting a callable that takes (param_hint: str, message: str) and returns a formatted string.
  - *Acceptance Criterion*: The `BadParameter` instance stores the `format_func` and uses it within `format_message` if provided, overriding the default string interpolation.
- **R2**: Ensure `BadParameter.format_message` falls back to the default formatting logic if `format_func` is None.
  - *Acceptance Criterion*: Existing code raising `BadParameter` without a `format_func` continues to produce identical output to previous versions.

## Acceptance Criteria

- Users can inject custom error message logic into `BadParameter` without subclassing.
- The `format_message` method correctly prioritizes the custom `format_func` over the internal default template.

## Scope & Relevant Files

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing `BadParameter` constructor signatures.
- Do not modify the `UsageError` or `ClickException` base classes.
