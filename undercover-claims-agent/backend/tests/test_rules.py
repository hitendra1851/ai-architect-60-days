from concurrent.futures import ThreadPoolExecutor

import pytest

CLAIM = "/api/claims/CLM-1003"


@pytest.fixture
def post(client):
    return lambda action, **body: client.post(f"{CLAIM}/{action}", json=body)


@pytest.fixture
def decide(post):
    def send(decision, payout):
        post("start", thread_id="t1")
        return post(
            "decision",
            decision=decision,
            payout=payout,
            reason="Covered.",
            policy_section="7. Emergency Medical",
        )

    return send


def test_small_approval_is_paid(client, post, decide):
    approved = decide("approve", 370).json()
    assert approved["status"] == "in_progress"
    paid = post("payment", amount=370).json()
    assert paid["status"] == "decided"
    assert paid["payment"]["amount"] == 370
    assert paid["payment"]["signed_off_by"] is None
    assert post("payment", amount=370).status_code == 409
    assert client.get("/api/claims").json()[2]["payout"] == 370


@pytest.mark.parametrize("amount", [3750, 900])
def test_large_payment_is_blocked(client, post, decide, amount):
    assert decide("approve", 3750).json()["status"] == "waiting_for_signoff"
    response = post("payment", amount=amount)
    assert response.status_code == 409
    assert "sign-off" in response.json()["detail"]
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting_for_signoff"
    assert claim["payment"] is None


@pytest.mark.parametrize(("payout", "code"), [(1000.00, 200), (1000.01, 409)])
def test_the_limit(post, decide, payout, code):
    decide("approve", payout)
    assert post("payment", amount=payout).status_code == code


def test_sign_off_pays(post, decide):
    decide("approve", 3750)
    assert post("sign-off", handler_id="HND-99").status_code == 404
    claim = post("sign-off", handler_id="HND-01").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 3750
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert claim["payment"]["paid_at"]
    assert post("sign-off", handler_id="HND-01").status_code == 409


def test_sign_off_only_when_waiting_for_it(post, decide):
    decide("approve", 370)
    assert post("sign-off", handler_id="HND-01").status_code == 409


def test_wrong_amount_leaves_the_claim_unpaid(client, post, decide):
    decide("approve", 370)
    response = post("payment", amount=300)
    assert response.status_code == 409
    assert "$370.00" in response.json()["detail"]
    assert client.get(CLAIM).json()["status"] == "in_progress"


def test_payment_needs_an_approval(client, post):
    assert post("payment", amount=100).status_code == 409
    post("start", thread_id="t1")
    assert post("payment", amount=100).status_code == 409
    assert client.get(CLAIM).json()["status"] == "in_progress"


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_no_payout_without_approval(client, decide, decision):
    assert decide(decision, 50).status_code == 409
    assert decide(decision, 0).json()["status"] == "decided"
    assert decide("approve", 50).status_code == 409


def test_decision_rules(post, decide):
    body = {"payout": 0, "reason": "No.", "policy_section": "9"}
    assert post("decision", decision="decline", **body).status_code == 409
    assert decide("approve", 0).status_code == 409
    assert decide("approve", -5).status_code == 422
    decide("approve", 370)
    again = post("decision", decision="decline", **body)
    assert again.json()["detail"] == "This claim already has a decision."


def test_a_claim_fails_twice(client, post):
    assert post("failure", reason="Too early.").status_code == 409
    for thread_id, status in [("t1", "waiting"), ("t2", "left_for_handler")]:
        post("start", thread_id=thread_id)
        post("steps", kind="message", text=f"Hello from {thread_id}")
        failed = post("failure", reason="The model timed out.").json()
        assert failed["status"] == status
    assert [step["text"] for step in client.get(f"{CLAIM}/steps").json()] == [
        "Hello from t1",
        "This attempt failed. The model timed out.",
        "Hello from t2",
        "This attempt failed. The model timed out.",
    ]
    assert post("start", thread_id="t3").status_code == 409


@pytest.mark.parametrize(("decision", "payout"), [("approve", 370), ("decline", 0)])
def test_a_decision_is_final(client, post, decide, decision, payout):
    before = decide(decision, payout).json()
    assert post("start", thread_id="t2").status_code == 409
    assert post("failure", reason="Timed out.").status_code == 409
    assert client.get(CLAIM).json() == before


def test_a_released_claim_has_not_failed(client, post, decide):
    assert post("release", reason="Too early.").status_code == 409
    for _ in range(3):
        post("start", thread_id="t1")
        released = post("release", reason="No credit.").json()
        assert released["status"] == "waiting"
        assert released["failures"] == []
    assert "No credit." in client.get(f"{CLAIM}/steps").json()[-1]["text"]
    decide("approve", 370)
    assert post("release", reason="No credit.").status_code == 409
    assert client.get(CLAIM).json()["status"] == "in_progress"


def test_two_failures_at_once_count_once(client, post):
    post("start", thread_id="t1")
    with ThreadPoolExecutor(4) as pool:
        codes = list(
            pool.map(lambda _: post("failure", reason="Lost.").status_code, range(4))
        )
    assert sorted(codes) == [200, 409, 409, 409]
    assert client.get(CLAIM).json()["status"] == "waiting"


def test_two_payments_at_once_pay_once(post, decide):
    decide("approve", 370)
    with ThreadPoolExecutor(4) as pool:
        codes = list(
            pool.map(lambda _: post("payment", amount=370).status_code, range(4))
        )
    assert sorted(codes) == [200, 409, 409, 409]
