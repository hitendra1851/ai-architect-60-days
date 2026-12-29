import pytest

from backend.documents import DOCUMENTS, split
from backend.seed import DATA


def section(client, document, number):
    return client.get(f"/api/documents/{document}/sections/{number}")


def test_contents(client):
    contents = client.get("/api/documents").json()
    by_document = {
        name: [s for s in contents if s["document"] == name] for name in DOCUMENTS
    }
    assert len(by_document["claims_manual"]) == 14
    assert len(by_document["policy_wording"]) == 12
    notes = by_document["claims_manual"][6]
    assert (notes["number"], notes["title"]) == (7, "Interpretation notes")
    assert "Wild animals" in notes["topics"]
    assert "Electronics Plus" in by_document["policy_wording"][7]["topics"]
    assert "Carrier" in by_document["policy_wording"][11]["topics"]


@pytest.mark.parametrize("document", DOCUMENTS)
def test_nothing_is_lost(document):
    text = (DATA / f"{document}.md").read_text(encoding="utf-8")
    assert "## ".join(split(document)) == text


def test_one_section(client):
    meals = section(client, "claims_manual", 10).json()
    assert meals["title"] == "Meals without receipts"
    assert "$35 per traveler" in meals["text"]
    assert "Customer data" not in meals["text"]


@pytest.mark.parametrize(
    "document", ["evals", "customers", "..%2Fevals%2Fdecisions", "README"]
)
def test_only_the_two_documents(client, document):
    assert section(client, document, 1).status_code == 404


@pytest.mark.parametrize("number", [0, 15, -1])
def test_unknown_section(client, number):
    response = section(client, "claims_manual", number)
    assert response.status_code == 404
    assert "Use 1 to 14" in response.json()["detail"]


def test_unknown_document_names_the_right_ones(client):
    detail = section(client, "manual", 1).json()["detail"]
    assert "claims_manual or policy_wording" in detail
