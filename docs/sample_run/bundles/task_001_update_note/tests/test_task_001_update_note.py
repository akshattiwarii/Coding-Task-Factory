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

@pytest.mark.req("R1")
def test_update_note_success(client):
    # Create a note to update
    post_resp = client.post("/notes", json={
        "notebook_id": 1,
        "title": "Original Title",
        "body": "Original Body",
        "pinned": False,
        "tags": ["old"]
    })
    note_id = post_resp.get_json()["id"]

    # Update the note
    update_resp = client.put(f"/notes/{note_id}", json={
        "title": "Updated Title",
        "body": "Updated Body",
        "pinned": True,
        "tags": ["new"]
    })
    
    assert update_resp.status_code == 200
    data = update_resp.get_json()
    assert data["title"] == "Updated Title"
    assert data["body"] == "Updated Body"
    assert data["pinned"] is True
    assert data["tags"] == ["new"]
    assert data["id"] == note_id
    assert data["notebook_id"] == 1

@pytest.mark.req("R1")
@pytest.mark.req("R2")
def test_update_note_not_found(client):
    resp = client.put("/notes/9999", json={"title": "Ghost"})
    assert resp.status_code == 404
    assert "error" in resp.get_json()

@pytest.mark.req("R1")
@pytest.mark.req("R2")
def test_update_note_empty_title(client):
    # Create a note
    post_resp = client.post("/notes", json={
        "notebook_id": 1,
        "title": "Valid Title",
        "body": "Body"
    })
    note_id = post_resp.get_json()["id"]

    # Attempt to update with empty title
    resp = client.put(f"/notes/{note_id}", json={"title": ""})
    assert resp.status_code == 400
    assert "error" in resp.get_json()

@pytest.mark.req("R1")
def test_update_note_partial_fields(client):
    # Create a note
    post_resp = client.post("/notes", json={
        "notebook_id": 1,
        "title": "Keep Title",
        "body": "Change Body"
    })
    note_id = post_resp.get_json()["id"]

    # Update only body
    resp = client.put(f"/notes/{note_id}", json={"body": "New Body"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["title"] == "Keep Title"
    assert data["body"] == "New Body"
    assert data["id"] == note_id

@pytest.mark.req("R1")
def test_update_note_integrity(client):
    # Create a note
    post_resp = client.post("/notes", json={
        "notebook_id": 1,
        "title": "Title",
        "body": "Body"
    })
    note_id = post_resp.get_json()["id"]
    
    # Attempt to change ID or notebook_id in payload (should be ignored or rejected)
    resp = client.put(f"/notes/{note_id}", json={
        "id": 999,
        "notebook_id": 2,
        "title": "New Title"
    })
    
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["id"] == note_id
    assert data["notebook_id"] == 1
    assert data["title"] == "New Title"
