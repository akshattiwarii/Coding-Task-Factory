"""Flask application factory for todo_api."""

from __future__ import annotations

import sys
from pathlib import Path

from flask import Flask

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from api import todo_bp  # noqa: E402
from storage import TodoRepository  # noqa: E402


def create_app(repo: TodoRepository | None = None) -> Flask:
    """Create and configure the Todo Flask application."""
    app = Flask(__name__)
    app.config["TODO_REPO"] = repo if repo is not None else TodoRepository()
    app.register_blueprint(todo_bp)
    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5001, debug=False)
