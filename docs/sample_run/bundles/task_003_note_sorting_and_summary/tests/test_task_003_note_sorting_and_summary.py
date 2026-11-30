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

@pytest.mark.req("R2")
def test_note_summary_field(client):
    # Create a notebook
    nb = client.post("/notebooks", json={"name": "Summary Test"})
    nb_id = nb.get_json()["id"]
    
    # Create a note with a long body
    long_body = "A" * 60
    note_resp = client.post("/notes", json={
        "notebook_id": nb_id,
        "title": "Long Note",
        "body": long_body
    })
    note_id = note_resp.get_json()["id"]
    
    # Check GET /notes/<id>
    get_resp = client.get(f"/notes/{note_id}")
    data = get_resp.get_json()
    assert "summary" in data
    assert data["summary"] == "A" * 50
    
    # Check GET /notes
    list_resp = client.get("/notes")
    notes = list_resp.get_json()["notes"]
    found = next(n for n in notes if n["id"] == note_id)
    assert "summary" in found
    assert found["summary"] == "A" * 50

@pytest.mark.req("R1")
def test_notes_sorting_pinned(client):
    # Setup: Create notes with different pinned statuses
    nb = client.post("/notebooks", json={"name": "Sort Test"})
    nb_id = nb.get_json()["id"]
    
    client.post("/notes", json={"notebook_id": nb_id, "title": "Unpinned", "body": "b", "pinned": False})
    client.post("/notes", json={"notebook_id": nb_id, "title": "Pinned", "body": "b", "pinned": True})
    
    # Sort by pinned desc (pinned first)
    resp = client.get(f"/notes?sort_by=pinned&order=desc")
    notes = resp.get_json()["notes"]
    
    # Find the notes we just created (filtering by notebook_id if necessary, 
    # but here we assume the store is fresh or we filter by our nb_id)
    relevant = [n for n in notes if n["notebook_id"] == nb_id]
    assert relevant[0]["pinned"] is True
    assert relevant[1]["pinned"] is False

@pytest.mark.req("R1")
def test_notes_sorting_title(client):
    # Setup: Create notes with different titles
    nb = client.post("/notebooks", json={"name": "Title Sort Test"})
    nb_id = nb.get_json()["id"]
    
    client.post("/notes", json={"notebook_id": nb_id, "title": "Alpha", "body": "b"})
    client.post("/notes", json={"notebook_id": nb_id, "title": "Beta", "body": "b"})
    
    # Sort by title asc
    resp = client.get(f"/notes?sort_by=title&order=asc")
    notes = [n for n in resp.get_json()["notes"] if n["notebook_id"] == nb_id]
    
    assert notes[0]["title"] == "Alpha"
    assert notes[1]["title"] == "Beta"
    
    # Sort by title desc
    resp_desc = client.get(f"/notes?sort_by=title&order=desc")
    notes_desc = [n for n in resp_desc.get_json()["notes"] if n["notebook_id"] == nb_id]
    
    assert notes_desc[0]["title"] == "Beta"
    assert notes_desc[1]["title"] == "Alpha"

@pytest.mark.req("R1")
def test_notes_invalid_sort_params(client):
    # Test that invalid sort parameters don't crash the app (should return 200 or 400 depending on implementation)
    # Assuming standard behavior is to ignore or return 400
    resp = client.get("/notes?sort_by=invalid&order=asc")
    assert resp.status_code in [200, 400]
