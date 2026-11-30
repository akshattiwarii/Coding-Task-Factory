"""In-memory repository for projects and todo items."""

from __future__ import annotations

from models import Project, TodoItem


class TodoError(ValueError):
    """Domain error carrying an HTTP status code."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class TodoRepository:
    """Deterministic in-memory store for projects and todos."""

    VALID_PRIORITIES = {"low", "medium", "high"}

    def __init__(self, seed_defaults: bool = True) -> None:
        self.projects: dict[int, Project] = {}
        self.todos: dict[int, TodoItem] = {}
        self._next_project_id = 1
        self._next_todo_id = 1
        if seed_defaults:
            self._seed()

    def _seed(self) -> None:
        p1 = self.create_project("Backend", "Core API services")
        p2 = self.create_project("Docs", "Developer documentation")
        self.create_todo(p1.id, "Add health endpoint", priority="high", tags=["infra"])
        self.create_todo(p1.id, "Write unit tests", priority="medium", tags=["qa"])
        self.create_todo(p2.id, "Update quickstart", priority="low", tags=["docs"])

    def create_project(self, name: str, description: str = "") -> Project:
        """Create and persist a project."""
        clean = name.strip()
        if not clean:
            raise TodoError("Project name cannot be empty", 400)
        project = Project(id=self._next_project_id, name=clean, description=description.strip())
        self.projects[project.id] = project
        self._next_project_id += 1
        return project

    def get_project(self, project_id: int) -> Project:
        """Retrieve a project by ID or raise 404."""
        project = self.projects.get(project_id)
        if project is None:
            raise TodoError(f"Project {project_id} not found", 404)
        return project

    def list_projects(self) -> list[Project]:
        """List all projects."""
        return list(self.projects.values())

    def create_todo(
        self,
        project_id: int,
        title: str,
        priority: str = "medium",
        tags: list[str] | None = None,
    ) -> TodoItem:
        """Create a new todo item inside an existing project."""
        self.get_project(project_id)
        clean_title = title.strip()
        if not clean_title:
            raise TodoError("Todo title cannot be empty", 400)
        if priority not in self.VALID_PRIORITIES:
            raise TodoError(f"Invalid priority: {priority}", 400)
        todo = TodoItem(
            id=self._next_todo_id,
            project_id=project_id,
            title=clean_title,
            priority=priority,
            completed=False,
            tags=list(tags or []),
        )
        self.todos[todo.id] = todo
        self._next_todo_id += 1
        return todo

    def get_todo(self, todo_id: int) -> TodoItem:
        """Retrieve a todo item by ID or raise 404."""
        todo = self.todos.get(todo_id)
        if todo is None:
            raise TodoError(f"Todo {todo_id} not found", 404)
        return todo

    def list_todos(
        self,
        project_id: int | None = None,
        completed: bool | None = None,
    ) -> list[TodoItem]:
        """List todo items with optional project_id and completed filters."""
        items = list(self.todos.values())
        if project_id is not None:
            items = [t for t in items if t.project_id == project_id]
        if completed is not None:
            items = [t for t in items if t.completed == completed]
        return items

    def complete_todo(self, todo_id: int) -> TodoItem:
        """Mark a todo item as completed."""
        todo = self.get_todo(todo_id)
        todo.completed = True
        return todo

    def delete_todo(self, todo_id: int) -> None:
        """Delete a todo item by ID."""
        self.get_todo(todo_id)
        del self.todos[todo_id]
