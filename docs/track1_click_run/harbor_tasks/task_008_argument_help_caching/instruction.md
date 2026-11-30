# Add memoization for Argument help records

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a `memoize_help_record` boolean parameter (default `False`) to the `Argument.__init__` method.
  - *Acceptance Criterion*: The `Argument` constructor accepts the new parameter without affecting existing positional or keyword arguments.
- **R2**: Implement a caching mechanism in `Argument.get_help_record` that stores the result in a private `_cached_help_record` attribute if `memoize_help_record` is `True`.
  - *Acceptance Criterion*: Subsequent calls to `get_help_record` for an `Argument` instance with `memoize_help_record=True` return the cached value instead of re-computing it.

## Acceptance Criteria

- Help records for arguments with `memoize_help_record=True` are computed only once per instance.
- The performance of help generation improves for CLI structures with a high number of repeated or complex arguments.
- Existing behavior for arguments with `memoize_help_record=False` remains unchanged.

## Scope & Relevant Files

- `src/click/core.py`

## Constraints

- Must not modify the existing `to_info_dict` schema.
- Must ensure thread-safety is not compromised if the same Argument instance is shared across contexts.
- Must maintain backwards compatibility with existing `Argument` usage.
