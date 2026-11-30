"""Domain models for the Flask notes application."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Notebook:
    """Collection grouping notes."""

    id: int
    name: str


@dataclass
class Note:
    """Text note with optional tags and pinned flag."""

    id: int
    notebook_id: int
    title: str
    body: str
    pinned: bool = False
    tags: list[str] = field(default_factory=list)
