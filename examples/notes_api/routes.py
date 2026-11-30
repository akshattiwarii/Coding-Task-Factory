"""Flask routes for the notes API."""

from __future__ import annotations

from dataclasses import asdict

from flask import Blueprint, current_app, jsonify, request
from store import NotesError, NotesStore

notes_bp = Blueprint("notes_api", __name__)


def _store() -> NotesStore:
    return current_app.config["NOTES_STORE"]


@notes_bp.errorhandler(NotesError)
def handle_notes_error(err: NotesError):
    """Return structured JSON error response."""
    return jsonify({"error": err.message}), err.status_code


@notes_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok"}), 200


@notes_bp.get("/notebooks")
def list_notebooks():
    """List all notebooks."""
    return jsonify({"notebooks": [asdict(n) for n in _store().list_notebooks()]}), 200


@notes_bp.post("/notebooks")
def create_notebook():
    """Create a notebook."""
    payload = request.get_json(silent=True) or {}
    nb = _store().create_notebook(name=payload.get("name", ""))
    return jsonify(asdict(nb)), 201


@notes_bp.get("/notes")
def list_notes():
    """List notes with optional notebook_id filter."""
    nb_raw = request.args.get("notebook_id")
    nb_id = int(nb_raw) if nb_raw is not None else None
    notes = _store().list_notes(notebook_id=nb_id)
    return jsonify({"notes": [asdict(n) for n in notes]}), 200


@notes_bp.post("/notes")
def create_note():
    """Create a new note."""
    payload = request.get_json(silent=True) or {}
    nb_id = payload.get("notebook_id")
    if not isinstance(nb_id, int):
        return jsonify({"error": "notebook_id must be an integer"}), 400
    note = _store().create_note(
        notebook_id=nb_id,
        title=payload.get("title", ""),
        body=payload.get("body", ""),
        pinned=bool(payload.get("pinned", False)),
        tags=payload.get("tags"),
    )
    return jsonify(asdict(note)), 201


@notes_bp.get("/notes/<int:note_id>")
def get_note(note_id: int):
    """Retrieve a note by ID."""
    return jsonify(asdict(_store().get_note(note_id))), 200


@notes_bp.delete("/notes/<int:note_id>")
def delete_note(note_id: int):
    """Delete a note by ID."""
    _store().delete_note(note_id)
    return jsonify({"deleted": note_id}), 200
