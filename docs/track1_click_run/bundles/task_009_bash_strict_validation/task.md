# Add strict mode validation to BashComplete

- **Task ID**: `task_009_bash_strict_validation`
- **Type**: `add_validation`
- **Domain Entity**: `bashcomplete`
- **Difficulty**: `hard`

## Requirements

- **R1**: Add a 'strict' boolean parameter to the BashComplete constructor, defaulting to False.
  - *Acceptance*: The BashComplete class accepts a 'strict' keyword argument during initialization.
- **R2**: Modify BashComplete._check_version to raise a ClickException when 'strict' is True and the detected Bash version is unsupported, instead of printing a warning to stderr.
  - *Acceptance*: When strict=True, an unsupported Bash version causes the process to terminate with a ClickException; when strict=False, it continues to emit a warning to stderr.

## Acceptance Criteria

- BashComplete correctly handles the 'strict' flag to toggle between warning-only and exception-raising behavior during version validation.
- The implementation maintains backward compatibility for existing users who rely on the default warning-only behavior.

## Files Likely Touched

- `src/click/shell_completion.py`

## Constraints

- Must not modify existing exception classes or legacy introspection schemas.
- Must remain self-contained within the BashComplete class.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_bash_complete_strict_parameter | YES |
| R2 | test_bash_complete_no_bash_found_strict, test_bash_complete_non_strict_unsupported_version_warns, test_bash_complete_strict_unsupported_version_raises, test_bash_complete_supported_version_no_error | YES |
