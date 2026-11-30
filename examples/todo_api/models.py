"""Domain models for the Flask todo and project API."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Project:
    """Logical project grouping todo items."""

    id: int
    name: str
    description: str = ""


@dataclass
class TodoItem:
    """Single actionable todo item."""

    id: int
    project_id: int
    title: str
    priority: str = "medium"
    completed: bool = False
    tags: list[str] = field(default_factory=list)
