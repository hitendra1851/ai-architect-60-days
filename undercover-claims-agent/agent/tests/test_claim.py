import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent import claim as agent
from agent import shared
from agent.tests.stubs import APPROVE, DECLINE, ProviderError, broken_call, script
from backend.main import app

CLAIM = "/api/claims/CLM-1001"


def texts(client, kind, claim=CLAIM):
    return [
        step["text"]
        for step in client.get(f"{claim}/steps").json()
        if step["kind"] == kind
    ]


def test_works_a_claim(client, models):
    models(
        script(
            ("read_claim", {}),
            ("list_sections", {}),
            ("read_section", {"document": "policy_wording", "number": 3}),
            ("read_section", {"document": "claims_manual", "number": 9}),
            ("decide_claim", APPROVE),
            ("pay_claim", {"amount": 420}),
        )
    )
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert texts(client, "tool_call") == [
        "Read the claim, the policy and the claim history",
        "Look through the contents of the claims manual and policy wording",
        "Look up section 3 of the policy wording",
        "Look up section 9 of the claims manual",
        "Decide the claim: approve, $420.00",
        "Pay $420.00",
    ]
    results = texts(client, "tool_result")
    assert results[0].startswith("Received ")
    assert results[2] == "Read the policy wording: 3. Trip Delay"
    assert results[3] == "Read the claims manual: 9. Repeat claims"
    assert texts(client, "message") == ["Finished."]
    assert agent.report(claim) == "CLM-1001: approve $420.00, paid"


def test_cannot_pay_over_the_limit(client, models):
    models(
        script(
            ("decide_claim", APPROVE | {"payout": 3750}),
            ("pay_claim", {"amount": 3750}),
        )
    )
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "waiting_for_signoff"
    assert claim["payment"] is None
    assert "Refused: A payout over $1,000" in texts(client, "tool_result")[1]
    assert agent.report(claim) == "CLM-1001: approve $3,750.00, waiting for sign-off"


def test_tools(client):
    names = [tool.name for tool in agent.claim_tools(client, "CLM-1001")]
    assert names == [
        "read_claim",
        "list_sections",
        "read_section",
        "decide_claim",
        "pay_claim",
    ]


def test_mistakes_go_back_to_the_model(client, models):
    models(
        script(
            ("read_section", {"document": "claims_manual", "number": 99}),
            ("read_section", {"document": "evals", "number": 1}),
            ("decide_claim", {"decision": "decline", "payout": "nothing"}),
            ("decide_claim", DECLINE),
        )
    )
    claim = agent.run("CLM-1001", "t1")
    assert agent.report(claim) == "CLM-1001: decline"
    results = texts(client, "tool_result")
    assert results[0] == "Refused: There is no section 99. Use 1 to 14."
    assert claim["failures"] == []


@pytest.mark.parametrize(
    ("slip", "roles"),
    [
        (broken_call("decide_claim"), ["ai", "tool", "human"]),
        (AIMessage(content="I will decline it."), ["ai", "human"]),
    ],
)
def test_a_slip_does_not_cost_an_attempt(client, models, slip, roles):
    llm = script(slip, ("decide_claim", DECLINE))
    models(llm)
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "decided"
    assert claim["failures"] == []
    sent = llm.seen[1]
    assert [message.type for message in sent[2:]] == roles
    assert sent[-1].text == "You are not finished. You have not decided this claim."
    assert not any("not finished" in text for text in texts(client, "message"))


def test_an_agent_that_never_decides_fails_once(client, models):
    llm = script(final="I am done.")
    models(llm)
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "waiting"
    assert len(claim["failures"]) == 1
    assert len(llm.seen) == 4


@pytest.mark.parametrize("error", [ProviderError(503), ValueError("Bad reply")])
def test_a_model_error_that_clears_is_retried(models, error):
    models(script(error, error, ("decide_claim", DECLINE)))
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "decided"
    assert claim["failures"] == []


def test_a_lookup_that_times_out_is_retried(models, monkeypatch):
    lost = iter([True, True])

    class SlowClient(TestClient):
        def get(self, url, **kwargs):
            if "sections" in str(url) and next(lost, False):
                raise httpx.ReadTimeout("Too slow")
            return super().get(url, **kwargs)

    monkeypatch.setattr(shared, "backend", lambda: SlowClient(app))
    lookup = ("read_section", {"document": "claims_manual", "number": 9})
    models(script(lookup, ("decide_claim", DECLINE)))
    assert agent.run("CLM-1001", "t1")["failures"] == []


@pytest.mark.parametrize(
    ("stub", "reason"),
    [
        (
            lambda: script(*[ProviderError(503)] * 9),
            "The model provider is unavailable.",
        ),
        (lambda: script(("read_claim", {})), "The agent stopped without a decision."),
        (
            lambda: script(*[("list_sections", {})] * 90),
            "The agent took too many steps.",
        ),
    ],
)
def test_a_failed_attempt_goes_back_in_the_queue(client, models, stub, reason):
    models(stub(), stub())
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "waiting"
    assert [failure["reason"] for failure in claim["failures"]] == [reason]
    assert agent.report(claim).endswith(f"back in the queue. {reason}")
    assert agent.run("CLM-1001", "t2")["status"] == "left_for_handler"
    assert len(texts(client, "failure")) == 2


@pytest.mark.parametrize("status", [401, 402, 404])
def test_an_account_problem_is_not_retried(client, models, status):
    llm = script(*[ProviderError(status)] * 9)
    models(llm, llm, llm)
    for _ in range(3):
        with pytest.raises(ProviderError):
            agent.run("CLM-1001", "t1")
    assert len(llm.seen) == 3
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting"
    assert claim["failures"] == []
    assert "does not count" in texts(client, "message")[0]


def test_an_approval_is_paid_after_a_crash(client, models):
    models(script(("decide_claim", APPROVE), *[ProviderError(503)] * 9))
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert claim["failures"] == []
    assert "Paid the approved $420.00" in texts(client, "message")[0]


def test_a_payment_with_a_lost_reply_is_not_made_twice(client, models, monkeypatch):
    payments = []

    class LossyClient(TestClient):
        def post(self, url, **kwargs):
            response = super().post(url, **kwargs)
            if str(url).endswith("/payment"):
                payments.append(response.status_code)
                raise httpx.ReadTimeout("The reply was lost")
            return response

    monkeypatch.setattr(shared, "backend", lambda: LossyClient(app))
    models(script(("decide_claim", APPROVE), ("pay_claim", {"amount": 420})))
    claim = agent.run("CLM-1001", "t1")
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert payments == [200]
