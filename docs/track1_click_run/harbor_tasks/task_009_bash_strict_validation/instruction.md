# Add strict mode validation to BashComplete

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a 'strict' boolean parameter to the BashComplete constructor, defaulting to False.
  - *Acceptance Criterion*: The BashComplete class accepts a 'strict' keyword argument during initialization.
- **R2**: Modify BashComplete._check_version to raise a ClickException when 'strict' is True and the detected Bash version is unsupported, instead of printing a warning to stderr.
  - *Acceptance Criterion*: When strict=True, an unsupported Bash version causes the process to terminate with a ClickException; when strict=False, it continues to emit a warning to stderr.

## Acceptance Criteria

- BashComplete correctly handles the 'strict' flag to toggle between warning-only and exception-raising behavior during version validation.
- The implementation maintains backward compatibility for existing users who rely on the default warning-only behavior.

## Scope & Relevant Files

- `src/click/shell_completion.py`

## Constraints

- Must not modify existing exception classes or legacy introspection schemas.
- Must remain self-contained within the BashComplete class.
