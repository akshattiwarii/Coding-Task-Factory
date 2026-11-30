# Add strict option name validation to BadOptionUsage

Implement the following feature/behavioral extension on `click` (base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`):

## Requirements

- **R1**: Add a 'strict' boolean parameter to the BadOptionUsage.__init__ method, defaulting to False.
  - *Acceptance Criterion*: The constructor signature is updated to accept 'strict: bool = False' as the final argument.
- **R2**: If 'strict' is True, validate that the provided 'option_name' starts with a valid CLI prefix ('-' or '--'). If the validation fails, raise a ValueError with the message 'Invalid option name format: {option_name}'.
  - *Acceptance Criterion*: BadOptionUsage('invalid', 'msg', strict=True) raises ValueError, while BadOptionUsage('--valid', 'msg', strict=True) proceeds normally.

## Acceptance Criteria

- BadOptionUsage enforces strict option prefix validation when the strict flag is enabled.
- Existing usage of BadOptionUsage remains unaffected by default.

## Scope & Relevant Files

- `src/click/exceptions.py`

## Constraints

- Must maintain backwards compatibility with existing positional arguments in __init__.
- Do not modify existing exception hierarchy or base class behavior.
