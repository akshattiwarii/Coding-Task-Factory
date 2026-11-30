"""Flask application entrypoint for the shop app."""

from __future__ import annotations

import sys
from pathlib import Path

from flask import Flask

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from routes import api_bp  # noqa: E402
from store import ShopStore  # noqa: E402


def create_app(store: ShopStore | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config["SHOP_STORE"] = store if store is not None else ShopStore()
    app.register_blueprint(api_bp)
    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000, debug=False)
