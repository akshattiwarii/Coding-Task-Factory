"""Baseline pytest suite for notes_api."""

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


def test_create_notebook_and_note(client):
    nb = client.post("/notebooks", json={"name": "Ideas"})
    assert nb.status_code == 201
    nb_id = nb.get_json()["id"]

    note = client.post(
        "/notes",
        json={"notebook_id": nb_id, "title": "Hackathon", "body": "Build taskgen", "tags": ["ai"]},
    )
    assert note.status_code == 201
    assert note.get_json()["title"] == "Hackathon"


def test_filter_and_delete_note(client):
    res = client.get("/notes?notebook_id=1")
    assert res.status_code == 200
    assert len(res.get_json()["notes"]) == 1

    del_res = client.delete("/notes/2")
    assert del_res.status_code == 200
    assert client.get("/notes/2").status_code == 404
