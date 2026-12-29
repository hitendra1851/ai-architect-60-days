import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from backend.db import SCHEMA, connect
from backend.main import app
from backend.seed import seed


def start(client, max_claims=5):
    return client.post("/api/runs", json={"max_claims": max_claims}).json()


def current(client):
    return client.get("/api/runs/current").json()


def test_no_run_yet(client):
    assert current(client) is None


def test_todos_are_stored_and_replaced(client):
    run = start(client)
    assert run["todos"] == []
    url = f"/api/runs/{run['run_id']}/todos"
    first = [
        {"text": "CLM-1002", "status": "in_progress"},
        {"text": "CLM-1001", "status": "to_do"},
    ]
    client.put(url, json={"todos": first})
    assert current(client)["todos"] == first
    second = [
        {"text": "CLM-1002", "status": "done"},
        {"text": "CLM-1001", "status": "left_for_handler"},
        {"text": "Write the summary", "status": "in_progress"},
    ]
    assert client.put(url, json={"todos": second}).json()["todos"] == second
    assert current(client)["todos"] == second


def test_current_run_is_the_latest(client):
    first = start(client)
    finished = client.post(
        f"/api/runs/{first['run_id']}/finish", json={"summary": "Two decided."}
    ).json()
    assert finished["summary"] == "Two decided."
    assert finished["finished_at"]
    second = start(client, 3)
    assert current(client) == second
    assert (second["max_claims"], second["finished_at"]) == (3, None)


def test_bad_requests(client):
    assert client.post("/api/runs", json={"max_claims": 0}).status_code == 422
    assert client.put("/api/runs/9/todos", json={"todos": []}).status_code == 404
    assert client.post("/api/runs/9/finish", json={"summary": ""}).status_code == 404


def test_a_database_from_the_pilot_still_works(tmp_path, monkeypatch):
    path = str(tmp_path / "pilot.db")
    monkeypatch.setenv("UNDERCOVER_DB", path)
    pilot_schema = SCHEMA.split("CREATE TABLE IF NOT EXISTS failures")[0]
    with closing(sqlite3.connect(path)) as db:
        db.executescript(pilot_schema)
    with TestClient(app) as client:
        start(client)
        claim = "/api/claims/CLM-1001"
        client.post(f"{claim}/start", json={"thread_id": "t"})
        failed = client.post(f"{claim}/failure", json={"reason": "Lost."})
        assert failed.json()["status"] == "waiting"


def test_seed_clears_the_runs(client):
    run = start(client)
    todos = [{"text": "CLM-1001", "status": "to_do"}]
    client.put(f"/api/runs/{run['run_id']}/todos", json={"todos": todos})
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    client.post("/api/claims/CLM-1001/failure", json={"reason": "Lost."})
    with closing(connect()) as db:
        seed(db)
        assert db.execute("SELECT count(*) FROM failures").fetchone()[0] == 0
    assert current(client) is None
