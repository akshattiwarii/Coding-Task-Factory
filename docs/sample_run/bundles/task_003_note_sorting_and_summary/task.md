# Implement sorting and summary fields for notes

- **Task ID**: `task_003_note_sorting_and_summary`
- **Type**: `refactor`
- **Domain Entity**: `note`
- **Difficulty**: `hard`

## Requirements

- **R1**: Enhance GET /notes to support query parameters 'sort_by' (values: 'pinned', 'title') and 'order' (values: 'asc', 'desc').
  - *Acceptance*: The API returns notes sorted by the specified field and order; default behavior remains unchanged if parameters are missing.
- **R2**: Add a 'summary' field to the JSON representation of a Note, containing the first 50 characters of the 'body' field.
  - *Acceptance*: All endpoints returning note objects (GET /notes, GET /notes/<note_id>) include the 'summary' key in the JSON response.

## Acceptance Criteria

- GET /notes?sort_by=pinned&order=desc returns pinned notes before unpinned notes.
- GET /notes/<note_id> returns a JSON object containing the 'summary' field.
- Existing functionality for creating and deleting notes remains unaffected.

## Files Likely Touched

- `store.py`
- `routes.py`

## Constraints

- Must maintain backwards compatibility with existing API clients by ensuring the 'summary' field is added without removing existing fields.
- Sorting logic must be implemented within the NotesStore class to maintain separation of concerns.

## Requirement-to-Test Traceability

| Requirement | Tests | Covered |
| --- | --- | --- |
| R1 | test_notes_invalid_sort_params, test_notes_sorting_pinned, test_notes_sorting_title | YES |
| R2 | test_note_summary_field | YES |
