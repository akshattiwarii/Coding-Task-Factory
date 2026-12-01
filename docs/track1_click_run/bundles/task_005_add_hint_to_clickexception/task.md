# Add a public hint parameter to ClickException

- **Task ID**: `task_005_add_hint_to_clickexception`
- **Type**: `add_feature`
- **Domain Entity**: `clickexception`
- **Difficulty**: `medium`

## Requirements

- **R1**: Add an optional `hint` parameter (type `str | None`) to the `ClickException.__init__` method and store it as a public instance attribute.
  - *Acceptance*: The `ClickException` constructor accepts a `hint` keyword argument without breaking existing positional `message` arguments.
- **R2**: Update the `ClickException.show()` method to check for the presence of the `hint` attribute. If present, print the hint on a new line following the error message, prefixed with 'Hint: '.
  - *Acceptance*: Calling `show()` on a `ClickException` instance with a hint results in the output: 'Error: <message>
Hint: <hint>'.

## Acceptance Criteria

- The `ClickException` class supports an optional `hint` attribute.
- The `show()` method automatically formats and displays the hint if it is provided.
- Existing `ClickException` subclasses remain functional without requiring changes.

## Files Likely Touched

- `src/click/exceptions.py`

## Constraints

- The `hint` parameter must default to `None` to maintain backwards compatibility.
- The hint output must be formatted using the same `echo` utility and `show_color` settings as the main error message.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_click_exception_hint_init, test_click_exception_no_hint_init, test_click_exception_positional_message, test_click_exception_subclass_compatibility | YES |
| R2 | test_click_exception_show_direct, test_click_exception_show_with_hint, test_click_exception_show_without_hint, test_click_exception_subclass_compatibility | YES |
