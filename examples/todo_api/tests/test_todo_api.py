"""Baseline pytest suite for todo_api."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_create_project_and_todo(client):
    proj = client.post("/projects", json={"name": "Mobile", "description": "iOS app"})
    assert proj.status_code == 201
    proj_id = proj.get_json()["id"]

    todo = client.post(
        "/todos",
        json={"project_id": proj_id, "title": "Setup CI", "priority": "high"},
    )
    assert todo.status_code == 201
    assert todo.get_json()["title"] == "Setup CI"


def test_complete_and_filter_todos(client):
    resp = client.post("/todos/1/complete")
    assert resp.status_code == 200
    assert resp.get_json()["completed"] is True

    done = client.get("/todos?completed=true")
    assert done.status_code == 200
    assert len(done.get_json()["todos"]) == 1


def test_delete_todo(client):
    resp = client.delete("/todos/2")
    assert resp.status_code == 200
    assert client.delete("/todos/2").status_code == 404
