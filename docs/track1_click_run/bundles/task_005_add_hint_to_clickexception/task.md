# Add optional hint support to ClickException

- **Task ID**: `task_005_add_hint_to_clickexception`
- **Type**: `add_feature`
- **Domain Entity**: `clickexception`
- **Difficulty**: `medium`

## Requirements

- **R1**: Update the ClickException.__init__ method to accept an optional 'hint' parameter (defaulting to None) and store it as an instance attribute.
  - *Acceptance*: ClickException instances can be initialized with a hint string, and the attribute is accessible via self.hint.
- **R2**: Modify the ClickException.show method to check for the presence of the 'hint' attribute. If present, append the hint to the output, formatted on a new line following the error message.
  - *Acceptance*: Calling show() on a ClickException with a hint displays the error message followed by the hint on the next line in the output stream.

## Acceptance Criteria

- ClickException supports an optional hint parameter in its constructor.
- The show() method automatically renders the hint if provided, ensuring consistent error reporting across custom exceptions.
- Existing subclasses like UsageError remain functional without modification.

## Files Likely Touched

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing positional arguments in ClickException.__init__.
- Do not modify the existing signature of UsageError or other subclasses.
- The hint must be displayed using the same color settings as the main error message.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_click_exception_backwards_compatibility, test_click_exception_hint_attribute | YES |
| R2 | test_click_exception_backwards_compatibility, test_click_exception_color_consistency, test_click_exception_show_displays_hint, test_click_exception_show_no_hint_behavior | YES |
