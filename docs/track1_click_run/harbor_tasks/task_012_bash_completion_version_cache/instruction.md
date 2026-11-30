# Add class-level caching for Bash version check in shell completion

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Introduce a class-level boolean attribute `_version_checked` in `BashComplete` to track if the expensive Bash version check has already been performed.
  - *Acceptance Criterion*: The `_version_checked` attribute is initialized to `False` and updated to `True` after the first successful execution of `_check_version`.
- **R2**: Modify `BashComplete.source()` to check the `_version_checked` state before invoking `_check_version()`.
  - *Acceptance Criterion*: The `subprocess.run` call within `_check_version` is executed exactly once per process lifetime, regardless of how many times `source()` is called.

## Acceptance Criteria

- The `subprocess.run` call in `_check_version` is executed only once per process lifetime when `source()` is called multiple times.
- The `BashComplete.source()` method continues to return the correct shell script string without regressions.

## Scope & Relevant Files

- `src/click/shell_completion.py`

## Constraints

- Must not change the public signature of `source()`.
- Must maintain process-wide state for the cache.
