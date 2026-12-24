import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import main
from agent.__main__ import main as command
from backend.main import app

APPROVE = {
    "decision": "approve",
    "payout": 420,
    "reason": "The delay is covered.",
    "policy_section": "3. Trip Delay",
}


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def script(*calls):
    """Script a model that makes each tool call in turn, then finishes."""
    replies = [
        AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": str(i)}])
        for i, (name, args) in enumerate(calls)
    ]
    return StubModel(messages=iter([*replies, AIMessage(content="Finished.")]))


@pytest.fixture(autouse=True)
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    with TestClient(app) as test_client:
        yield test_client


def test_works_a_claim(client):
    llm = script(
        ("read_claim", {}),
        ("read_policy_wording", {}),
        ("decide_claim", APPROVE),
        ("pay_claim", {"amount": 420}),
    )
    claim = main.run("CLM-1001", "t1", llm)
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["text"] for s in steps if s["kind"] == "tool_call"] == [
        "Read the claim, the policy and the claim history",
        "Read the policy wording",
        "Decide the claim: approve, $420.00",
        "Pay $420.00",
    ]
    assert steps[1]["text"].startswith("Received ")
    assert steps[-1] | {"step_id": 0, "created_at": ""} == {
        "step_id": 0,
        "created_at": "",
        "kind": "message",
        "text": "Finished.",
    }


def test_cannot_pay_over_the_limit(client):
    llm = script(
        ("decide_claim", APPROVE | {"payout": 3750}), ("pay_claim", {"amount": 3750})
    )
    claim = main.run("CLM-1003", "t1", llm)
    assert claim["status"] == "waiting_for_signoff"
    assert claim["payment"] is None
    steps = client.get("/api/claims/CLM-1003/steps").json()
    assert "Refused: A payout over $1,000" in steps[3]["text"]


def test_tools(client):
    names = [tool.name for tool in main.claim_tools(client, "CLM-1001")]
    assert names == ["read_claim", "read_policy_wording", "decide_claim", "pay_claim"]


def test_queue_runs_in_order_and_skips_the_rest(client, monkeypatch, capsys):
    decline = APPROVE | {"decision": "decline", "payout": 0}
    for n in range(1004, 1026):
        client.post(f"/api/claims/CLM-{n}/start", json={"thread_id": "t"})
        client.post(f"/api/claims/CLM-{n}/decision", json=decline)
    monkeypatch.setattr(main, "model", lambda: script(("decide_claim", decline)))
    assert command([]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.endswith("working")] == [
        "CLM-1001: working",
        "CLM-1002: working",
        "CLM-1003: working",
    ]


def test_one_claim_waits_for_sign_off(monkeypatch, capsys):
    llm = script(("decide_claim", APPROVE | {"payout": 3750}))
    monkeypatch.setattr(main, "model", lambda: llm)
    assert command(["CLM-1003"]) == 0
    assert "approve $3,750.00, waiting for sign-off" in capsys.readouterr().out


def test_unfinished_claim_is_an_error(monkeypatch, capsys):
    monkeypatch.setattr(main, "model", script)
    assert command(["CLM-1001"]) == 1
    assert "stopped before it was finished" in capsys.readouterr().out


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
