import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent import queue, shared
from agent.tests.stubs import APPROVE, DECLINE, ProviderError, script
from backend.main import app


def todo(claim_id, status):
    return {"text": claim_id, "status": status}


def plan(*todos):
    return ("write_todos", {"todos": list(todos)})


def plan_done(*claim_ids):
    return plan(*(todo(claim_id, "done") for claim_id in claim_ids))


def work(claim_id):
    return ("work_claim", {"claim_id": claim_id})


def declines():
    return script(("decide_claim", DECLINE))


def fails():
    return script(("read_claim", {}))


def statuses(client):
    return {c["claim_id"]: c["status"] for c in client.get("/api/claims").json()}


def tool_results(llm):
    return [m.text for m in llm.seen[-1] if m.type == "tool"]


def test_works_claims_in_the_order_the_model_chose(client, models):
    llm = script(
        ("list_waiting_claims", {}),
        plan(todo("CLM-1009", "in_progress"), todo("CLM-1002", "to_do")),
        work("CLM-1009"),
        work("CLM-1002"),
        plan(todo("CLM-1009", "done"), todo("CLM-1002", "done")),
        final="Two claims were declined.",
    )
    first, second = declines(), declines()
    models(llm, first, second)
    result = queue.run(2)
    assert result == queue.Result("Two claims were declined.")
    done = [i for i, status in statuses(client).items() if status == "decided"]
    assert done == ["CLM-1002", "CLM-1009"]
    assert list(statuses(client).values()).count("waiting") == 23

    results = tool_results(llm)
    assert results[0].startswith("This run may start 2 more")
    assert results[2:4] == ["CLM-1009: decline", "CLM-1002: decline"]
    assert "CLM-1009" in first.seen[0][-1].text
    assert [m.type for m in second.seen[0]] == ["system", "human"]
    assert second.seen[0][-1].text == "Work claim CLM-1002."

    saved = client.get("/api/runs/current").json()
    assert saved["todos"] == [todo("CLM-1009", "done"), todo("CLM-1002", "done")]
    assert saved["summary"] == "Two claims were declined."
    assert saved["finished_at"]


def test_the_cap(client, models):
    llm = script(
        plan_done("CLM-1001", "CLM-1002"),
        work("CLM-1001"),
        work("CLM-1002"),
        work("CLM-1003"),
    )
    models(llm, declines(), declines())
    assert queue.run(2).missed == []
    assert tool_results(llm)[3] == "Refused: this run is capped at 2 claims."
    assert statuses(client)["CLM-1003"] == "waiting"


def test_only_waiting_claims_are_worked(models):
    llm = script(
        work("CLM-1001"),
        plan_done("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1001"),
        work("CLM-9999"),
    )
    models(llm, declines())
    queue.run(1)
    results = tool_results(llm)
    assert results[0] == "Refused: add CLM-1001 to your to-do list first."
    assert results[2] == "CLM-1001: decline"
    assert results[3] == "Refused: CLM-1001 is not waiting in the queue."
    assert results[4] == "Refused: this run is capped at 1 claims."


def test_a_failed_claim_is_tried_again(client, models):
    llm = script(
        plan_done("CLM-1001", "CLM-1002"),
        work("CLM-1001"),
        work("CLM-1002"),
        ("list_waiting_claims", {}),
        work("CLM-1001"),
    )
    models(llm, fails(), declines(), declines())
    result = queue.run(2)
    assert not result.stopped_early
    assert result.missed == []
    results = tool_results(llm)
    assert "CLM-1001: failed and is back in the queue." in results[1]
    assert "(failed once in this run)" in results[3]
    assert results[4] == "CLM-1001: decline"
    assert statuses(client)["CLM-1001"] == "decided"


def test_a_claim_that_fails_twice_is_left_for_a_handler(client, models):
    llm = script(
        plan(todo("CLM-1001", "left_for_handler"), todo("CLM-1002", "done")),
        work("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1002"),
    )
    models(llm, fails(), fails(), declines())
    assert queue.run(2) == queue.Result("Finished.")
    assert "is left for a handler" in tool_results(llm)[2]
    assert statuses(client)["CLM-1001"] == "left_for_handler"
    assert statuses(client)["CLM-1002"] == "decided"


def sent_back(llm):
    return [m.text for m in llm.seen[-1] if m.text.startswith("You are not finished")]


def finishes_early(*later, final="Finished."):
    """Script an agent that works one claim and then tries to finish."""
    early = script(final="Done already.")
    planned = plan_done("CLM-1001", "CLM-1002")
    return script(planned, work("CLM-1001"), next(early.messages), *later, final=final)


def test_a_missed_claim_sends_the_agent_back(client, models):
    llm = finishes_early(work("CLM-1002"))
    models(llm, declines(), declines())
    assert queue.run(2) == queue.Result("Finished.")
    assert "not finished: CLM-1002" in sent_back(llm)[0]
    assert statuses(client)["CLM-1002"] == "decided"


def test_an_agent_that_keeps_missing_a_claim_ends_with_an_error(client, models):
    done = [next(script(final="Done already.").messages) for _ in range(2)]
    llm = finishes_early(*done)
    models(llm, declines())
    result = queue.run(2)
    assert result.missed == ["CLM-1002"]
    assert result.summary == "Finished. Not finished: CLM-1002."
    assert len(sent_back(llm)) == 3
    assert client.get("/api/runs/current").json()["finished_at"]


@pytest.mark.parametrize(
    ("written", "problem"),
    [
        (todo("CLM-1001", "in_progress"), "'CLM-1001' is still in progress"),
        (todo("CLM-1001", "left_for_handler"), "'CLM-1001' should be done"),
        (todo("Something else", "done"), "CLM-1001 has no item"),
    ],
)
def test_a_wrong_list_sends_the_agent_back(models, written, problem):
    early = next(script(final="Done already.").messages)
    llm = script(
        plan_done("CLM-1001"),
        work("CLM-1001"),
        plan(written),
        early,
        plan_done("CLM-1001"),
    )
    models(llm, declines())
    assert queue.run(1) == queue.Result("Finished.")
    assert problem in sent_back(llm)[0]


def test_a_blank_summary_sends_the_agent_back(models):
    blank = AIMessage(content="")
    llm = script(plan_done("CLM-1001"), work("CLM-1001"), blank, final="One declined.")
    models(llm, declines())
    assert queue.run(1).summary == "One declined."
    assert "write the summary" in sent_back(llm)[0]


def test_a_summary_that_stays_blank(models):
    models(script(plan_done("CLM-1001"), work("CLM-1001"), final=""), declines())
    assert queue.run(1).summary == "The agent gave no summary."


def test_a_list_that_stays_wrong_ends_with_an_error(client, models):
    llm = script(plan_done("CLM-1001"), work("CLM-1001"), work("CLM-1001"))
    models(llm, fails(), fails())
    result = queue.run(1)
    assert result.wrong_items == ["'CLM-1001' should be left for handler"]
    assert len(sent_back(llm)) == 3
    summary = client.get("/api/runs/current").json()["summary"]
    assert summary.endswith("wrong: 'CLM-1001' should be left for handler.")


def test_the_run_ends_cleanly_when_its_own_model_fails(client, models):
    models(
        script(plan_done("CLM-1001"), work("CLM-1001"), *[ProviderError(503)] * 9),
        declines(),
    )
    result = queue.run(5)
    assert result.stopped_early
    assert result.summary.startswith(
        "The run stopped early. The model provider is unavailable."
    )
    assert client.get("/api/runs/current").json()["finished_at"]
    assert "in_progress" not in statuses(client).values()


def test_no_credit_stops_the_run_and_blames_no_claim(client, models):
    ids = ["CLM-1001", "CLM-1002", "CLM-1003"]
    calls = [{"name": "work_claim", "args": {"claim_id": i}, "id": i} for i in ids]
    helpers = [script(ProviderError(402)) for _ in ids]
    models(script(plan_done(*ids), AIMessage(content="", tool_calls=calls)), *helpers)
    assert queue.run(5).stopped_early
    assert set(statuses(client).values()) == {"waiting"}
    assert sum(len(helper.seen) for helper in helpers) == 1
    for claim_id in ids:
        assert client.get(f"/api/claims/{claim_id}").json()["failures"] == []


def test_a_killed_run_is_recovered(client, models):
    for claim_id in ["CLM-1001", "CLM-1002"]:
        client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "killed"})
    client.post("/api/claims/CLM-1002/decision", json=APPROVE)
    models(script(plan_done("CLM-1001"), work("CLM-1001")), declines())
    assert queue.run(1).missed == []
    assert statuses(client)["CLM-1001"] == "decided"
    paid = client.get("/api/claims/CLM-1002").json()
    assert paid["status"] == "decided"
    assert paid["payment"]["amount"] == 420


def test_an_empty_queue(client):
    for claim_id in statuses(client):
        client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t"})
        client.post(f"/api/claims/{claim_id}/decision", json=DECLINE)
    assert queue.run(None).summary == "No claims are waiting."
    assert client.get("/api/runs/current").json() is None


@pytest.fixture
def lose(monkeypatch):
    """Lose requests to the backend, or only their replies, from a given one on."""

    def use(lost_method, end, *, reply=False, after=0, times=1):
        calls = iter(range(10_000))

        class LossyClient(TestClient):
            def request(self, method, url, **kwargs):
                hit = method == lost_method and str(url).endswith(end)
                lost = hit and after <= next(calls) < after + times
                if lost and not reply:
                    raise httpx.ReadTimeout("The request was lost")
                response = super().request(method, url, **kwargs)
                if lost:
                    raise httpx.ReadTimeout("The reply was lost")
                return response

        monkeypatch.setattr(shared, "backend", lambda: LossyClient(app))

    return use


@pytest.mark.parametrize("reply", [False, True])
@pytest.mark.parametrize(
    "lost",
    [
        ("POST", "CLM-1001/start", 0),
        ("POST", "CLM-1001/failure", 0),
        ("PUT", "/todos", 0),
        ("GET", "/api/claims", 2),
    ],
)
def test_a_lost_message_does_not_stop_the_run(client, models, lose, lost, reply):
    method, end, after = lost
    lose(method, end, after=after, reply=reply)
    llm = script(
        plan(todo("CLM-1001", "done"), todo("CLM-1002", "done")),
        ("list_waiting_claims", {}),
        work("CLM-1001"),
        work("CLM-1002"),
        work("CLM-1001"),
    )
    first = fails() if end.endswith("failure") else declines()
    models(llm, first, declines(), declines())
    result = queue.run(2)
    assert not result.stopped_early
    assert result.missed == []
    assert statuses(client)["CLM-1001"] == "decided"
    assert statuses(client)["CLM-1002"] == "decided"
    failures = client.get("/api/claims/CLM-1001").json()["failures"]
    assert len(failures) <= 1
    if end.endswith("failure"):
        assert len(failures) == 1


def test_a_claim_that_cannot_be_settled_does_not_stop_the_run(client, models, lose):
    lose("POST", "CLM-1001/failure", times=99)
    planned = plan_done("CLM-1001", "CLM-1002")
    models(script(planned, work("CLM-1001"), work("CLM-1002")), fails(), declines())
    result = queue.run(2)
    assert not result.stopped_early
    assert result.missed == ["CLM-1001"]
    assert statuses(client)["CLM-1002"] == "decided"


def test_a_claim_settled_late_is_tried_again(client, models, lose):
    lose("POST", "CLM-1001/failure", times=4)
    early = next(script(final="Done already.").messages)
    llm = script(plan_done("CLM-1001"), work("CLM-1001"), early, work("CLM-1001"))
    models(llm, fails(), declines())
    assert queue.run(1).missed == []
    assert "result is unknown" in tool_results(llm)[1]
    assert statuses(client)["CLM-1001"] == "decided"
