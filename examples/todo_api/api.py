"""Flask routes for the todo API."""

from __future__ import annotations

from dataclasses import asdict

from flask import Blueprint, current_app, jsonify, request
from storage import TodoError, TodoRepository

todo_bp = Blueprint("todo_api", __name__)


def _repo() -> TodoRepository:
    return current_app.config["TODO_REPO"]


@todo_bp.errorhandler(TodoError)
def handle_todo_error(err: TodoError):
    """Return structured JSON error response."""
    return jsonify({"error": err.message}), err.status_code


@todo_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok"}), 200


@todo_bp.get("/projects")
def list_projects():
    """List all projects."""
    return jsonify({"projects": [asdict(p) for p in _repo().list_projects()]}), 200


@todo_bp.post("/projects")
def create_project():
    """Create a project."""
    payload = request.get_json(silent=True) or {}
    project = _repo().create_project(
        name=payload.get("name", ""),
        description=payload.get("description", ""),
    )
    return jsonify(asdict(project)), 201


@todo_bp.get("/todos")
def list_todos():
    """List todos optionally filtered by project_id or completed."""
    project_raw = request.args.get("project_id")
    project_id = int(project_raw) if project_raw is not None else None
    completed_raw = request.args.get("completed")
    completed: bool | None = None
    if completed_raw is not None:
        completed = completed_raw.lower() == "true"
    todos = _repo().list_todos(project_id=project_id, completed=completed)
    return jsonify({"todos": [asdict(t) for t in todos]}), 200


@todo_bp.post("/todos")
def create_todo():
    """Create a todo item."""
    payload = request.get_json(silent=True) or {}
    project_id = payload.get("project_id")
    if not isinstance(project_id, int):
        return jsonify({"error": "project_id must be an integer"}), 400
    todo = _repo().create_todo(
        project_id=project_id,
        title=payload.get("title", ""),
        priority=payload.get("priority", "medium"),
        tags=payload.get("tags"),
    )
    return jsonify(asdict(todo)), 201


@todo_bp.post("/todos/<int:todo_id>/complete")
def complete_todo(todo_id: int):
    """Mark a todo item as completed."""
    todo = _repo().complete_todo(todo_id)
    return jsonify(asdict(todo)), 200


@todo_bp.delete("/todos/<int:todo_id>")
def delete_todo(todo_id: int):
    """Delete a todo item."""
    _repo().delete_todo(todo_id)
    return jsonify({"deleted": todo_id}), 200
