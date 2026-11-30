"""In-memory repository for notebooks and notes."""

from __future__ import annotations

from models import Note, Notebook


class NotesError(ValueError):
    """Domain error carrying an HTTP status code."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotesStore:
    """Deterministic in-memory store for notebooks and notes."""

    def __init__(self, seed_defaults: bool = True) -> None:
        self.notebooks: dict[int, Notebook] = {}
        self.notes: dict[int, Note] = {}
        self._next_notebook_id = 1
        self._next_note_id = 1
        if seed_defaults:
            self._seed()

    def _seed(self) -> None:
        nb1 = self.create_notebook("Work")
        nb2 = self.create_notebook("Personal")
        self.create_note(nb1.id, "Sprint Plan", "Finalize milestones", pinned=True, tags=["team"])
        self.create_note(nb2.id, "Groceries", "Milk, coffee, bread", tags=["home"])

    def create_notebook(self, name: str) -> Notebook:
        """Create and persist a notebook."""
        clean = name.strip()
        if not clean:
            raise NotesError("Notebook name cannot be empty", 400)
        nb = Notebook(id=self._next_notebook_id, name=clean)
        self.notebooks[nb.id] = nb
        self._next_notebook_id += 1
        return nb

    def get_notebook(self, notebook_id: int) -> Notebook:
        """Retrieve a notebook by ID or raise 404."""
        nb = self.notebooks.get(notebook_id)
        if nb is None:
            raise NotesError(f"Notebook {notebook_id} not found", 404)
        return nb

    def list_notebooks(self) -> list[Notebook]:
        """List all notebooks."""
        return list(self.notebooks.values())

    def create_note(
        self,
        notebook_id: int,
        title: str,
        body: str,
        pinned: bool = False,
        tags: list[str] | None = None,
    ) -> Note:
        """Create a note inside an existing notebook."""
        self.get_notebook(notebook_id)
        clean_title = title.strip()
        if not clean_title:
            raise NotesError("Note title cannot be empty", 400)
        note = Note(
            id=self._next_note_id,
            notebook_id=notebook_id,
            title=clean_title,
            body=body.strip(),
            pinned=pinned,
            tags=list(tags or []),
        )
        self.notes[note.id] = note
        self._next_note_id += 1
        return note

    def get_note(self, note_id: int) -> Note:
        """Retrieve a note by ID or raise 404."""
        note = self.notes.get(note_id)
        if note is None:
            raise NotesError(f"Note {note_id} not found", 404)
        return note

    def list_notes(self, notebook_id: int | None = None) -> list[Note]:
        """List notes optionally filtered by notebook_id."""
        items = list(self.notes.values())
        if notebook_id is not None:
            items = [n for n in items if n.notebook_id == notebook_id]
        return items

    def delete_note(self, note_id: int) -> None:
        """Delete a note by ID."""
        self.get_note(note_id)
        del self.notes[note_id]
