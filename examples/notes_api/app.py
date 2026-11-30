"""Flask application factory for notes_api."""

from __future__ import annotations

import sys
from pathlib import Path

from flask import Flask

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from routes import notes_bp  # noqa: E402
from store import NotesStore  # noqa: E402


def create_app(store: NotesStore | None = None) -> Flask:
    """Create and configure the Notes Flask application."""
    app = Flask(__name__)
    app.config["NOTES_STORE"] = store if store is not None else NotesStore()
    app.register_blueprint(notes_bp)
    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5002, debug=False)
