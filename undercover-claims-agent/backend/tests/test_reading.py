from contextlib import closing
from pathlib import Path

from backend.db import connect
from backend.seed import DATA, seed, seed_if_empty


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_queue(client):
    queue = client.get("/api/claims").json()
    assert [c["claim_id"] for c in queue] == [f"CLM-{n}" for n in range(1001, 1026)]
    assert {c["status"] for c in queue} == {"waiting"}
    assert queue[0]["customer_name"] == "Maya Patel"
    assert queue[0]["decision"] is None


def test_claim_in_full(client):
    claim = client.get("/api/claims/CLM-1002").json()
    assert claim["customer_name"] == "Tom Becker"
    assert claim["policy"]["plan"] == "premium"
    assert len(claim["items"]) == 6
    assert len(claim["documents"]) == 3
    assert len(claim["previous_claims"]) == 2
    assert claim["decision"] is None
    assert claim["payment"] is None


def test_claim_leaves_out_contact_details(client):
    text = client.get("/api/claims/CLM-1002").text
    private = ["email", "phone", "address", "date_of_birth", "tom.becker@", "Farwell"]
    assert [word for word in private if word in text] == []


def test_unknown_claim(client):
    assert client.get("/api/claims/CLM-1").status_code == 404
    assert client.get("/api/claims/CLM-1/steps").status_code == 404


def test_instructions_and_handlers(client):
    instructions = client.get("/api/instructions").json()
    assert "You run the claims queue" in instructions["queue"]
    assert "You are working one claim" in instructions["claim"]
    assert client.get("/api/policy-wording").status_code == 404
    assert len(client.get("/api/handlers").json()) == 3


def test_seed_resets_the_queue(client):
    with closing(connect()) as db:
        with db:
            db.execute("UPDATE claims SET status = 'decided'")
        seed_if_empty()
        assert client.get("/api/claims").json()[0]["status"] == "decided"
        assert seed(db) == 25
        assert seed(db) == 25
    queue = client.get("/api/claims").json()
    assert len(queue) == 25
    assert queue[0]["status"] == "waiting"


def test_seed_reads_only_its_own_files(client, monkeypatch):
    opened = []
    read_text = Path.read_text

    def spy(path, *args, **kwargs):
        opened.append(path)
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    with closing(connect()) as db:
        seed(db)
    names = ["claims.json", "customers.json", "handlers.json", "policies.json"]
    assert sorted(opened) == [DATA / name for name in names]


def test_every_operation_is_described(client):
    schema = client.get("/openapi.json").json()
    for path in schema["paths"].values():
        for operation in path.values():
            assert "_api_" not in operation["operationId"]
            assert operation["description"]
            assert all(p["required"] for p in operation.get("parameters", []))
            if body := operation.get("requestBody"):
                assert body["required"]
                name = body["content"]["application/json"]["schema"]["$ref"]
                model = schema["components"]["schemas"][name.split("/")[-1]]
                assert sorted(model["required"]) == sorted(model["properties"])
