# Implement Update Note Endpoint

- **Task ID**: `task_001_update_note`
- **Type**: `add_feature`
- **Domain Entity**: `note`
- **Difficulty**: `easy`

## Requirements

- **R1**: Add a PUT /notes/<int:note_id> endpoint to update an existing note's title, body, pinned status, or tags.
  - *Acceptance*: The endpoint should accept a JSON payload, update the note in the store, and return the updated note object with a 200 status code.
- **R2**: Implement the corresponding update_note method in the NotesStore class.
  - *Acceptance*: The method should raise a 404 NotesError if the note does not exist and a 400 NotesError if the provided title is empty.

## Acceptance Criteria

- Successfully update note fields via PUT request
- Return 404 for non-existent note IDs
- Maintain existing note ID and notebook_id integrity

## Files Likely Touched

- `routes.py`
- `store.py`

## Constraints

- Must not change the note's ID or notebook_id
- Must validate that the title is not empty if provided in the update payload

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_update_note_empty_title, test_update_note_integrity, test_update_note_not_found, test_update_note_partial_fields, test_update_note_success | YES |
| R2 | test_update_note_empty_title, test_update_note_not_found | YES |
