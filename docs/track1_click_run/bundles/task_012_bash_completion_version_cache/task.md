# Add class-level caching for Bash version check in shell completion

- **Task ID**: `task_012_bash_completion_version_cache`
- **Type**: `performance_fix`
- **Domain Entity**: `bashcomplete`
- **Difficulty**: `hard`

## Requirements

- **R1**: Introduce a class-level boolean attribute `_version_checked` in `BashComplete` to track if the expensive Bash version check has already been performed.
  - *Acceptance*: The `_version_checked` attribute is initialized to `False` and updated to `True` after the first successful execution of `_check_version`.
- **R2**: Modify `BashComplete.source()` to check the `_version_checked` state before invoking `_check_version()`.
  - *Acceptance*: The `subprocess.run` call within `_check_version` is executed exactly once per process lifetime, regardless of how many times `source()` is called.

## Acceptance Criteria

- The `subprocess.run` call in `_check_version` is executed only once per process lifetime when `source()` is called multiple times.
- The `BashComplete.source()` method continues to return the correct shell script string without regressions.

## Files Likely Touched

- `src/click/shell_completion.py`

## Constraints

- Must not change the public signature of `source()`.
- Must maintain process-wide state for the cache.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_bash_complete_no_regression_on_missing_bash, test_bash_complete_source_output_integrity, test_bash_complete_version_caching | YES |
| R2 | test_bash_complete_no_regression_on_missing_bash, test_bash_complete_source_output_integrity, test_bash_complete_version_caching | YES |
