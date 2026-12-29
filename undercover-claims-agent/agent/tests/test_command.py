import httpx
import pytest

from agent import queue, shared
from agent.__main__ import main as command
from agent.tests.stubs import DECLINE, ProviderError, StubModel, script


def declines():
    return script(("decide_claim", DECLINE))


def fails():
    return script(("read_claim", {}))


def test_one_claim(models, capsys):
    models(declines())
    assert command(["CLM-1001"]) == 0
    assert "CLM-1001: decline" in capsys.readouterr().out
    assert command(["CLM-1001"]) == 1
    assert "nothing to work" in capsys.readouterr().out


def test_one_claim_is_tried_twice(models, capsys):
    models(fails(), fails())
    assert command(["CLM-1001"]) == 0
    assert "failed twice and is left for a handler" in capsys.readouterr().out


def test_one_interrupted_claim(client, models):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "killed"})
    models(declines())
    assert command(["CLM-1001"]) == 0
    assert client.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_unknown_claim(capsys):
    assert command(["CLM-1"]) == 1
    assert "There is no claim CLM-1." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("ending", "code"),
    [
        ({}, 0),
        ({"missed": ["CLM-1002"]}, 1),
        ({"wrong_items": ["CLM-1002 has no item"]}, 1),
        ({"stopped_early": True}, 1),
    ],
)
def test_the_queue(monkeypatch, capsys, ending, code):
    asked = []
    result = queue.Result("All done.", **ending)
    monkeypatch.setattr(queue, "run", lambda cap: asked.append(cap) or result)
    assert command([]) == code
    assert command(["--max-claims", "5"]) == code
    assert asked == [None, 5]
    assert "All done." in capsys.readouterr().out


def test_the_cap_is_at_least_one():
    with pytest.raises(SystemExit):
        command(["--max-claims", "0"])


@pytest.mark.parametrize("args", [[], ["CLM-1001"]])
def test_no_key(client, monkeypatch, capsys, args):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert command(args) == 1
    assert capsys.readouterr().out.startswith("OPENROUTER_API_KEY is missing.")
    assert {c["status"] for c in client.get("/api/claims").json()} == {"waiting"}
    assert client.get("/api/claims/CLM-1001").json()["failures"] == []
    assert client.get("/api/runs/current").json() is None


def test_a_claim_id_with_a_cap_is_refused():
    with pytest.raises(SystemExit):
        command(["CLM-1001", "--max-claims", "5"])


@pytest.mark.parametrize("args", [[], ["CLM-1001"]])
def test_the_backend_is_off(monkeypatch, capsys, args):
    def refuse(request):
        raise httpx.ConnectError("Refused")

    off = httpx.MockTransport(refuse)
    monkeypatch.setattr(
        shared, "backend", lambda: httpx.Client(transport=off, base_url="http://off")
    )
    assert command(args) == 1
    said = capsys.readouterr().out
    assert said == "The backend is not running. Start it with npm run dev.\n"


@pytest.mark.parametrize(
    ("status", "sentence"),
    [
        (401, "OpenRouter refused the API key."),
        (402, "The OpenRouter account has no credit."),
        (404, "OpenRouter does not have this model."),
        (503, "The model provider is unavailable."),
    ],
)
@pytest.mark.parametrize("args", [[], ["CLM-1001"]])
def test_provider_errors_are_explained(models, capsys, args, status, sentence):
    models(*(script(*[ProviderError(status)] * 9) for _ in range(2)))
    code = command(args)
    assert code == (0 if args and status == 503 else 1)
    printed = capsys.readouterr()
    assert sentence in printed.out
    assert printed.err == ""


@pytest.mark.parametrize("args", [["--max-claims", "2"], ["CLM-1001"]])
def test_stopping_by_hand(client, models, capsys, args):
    class Interrupted(StubModel):
        def _generate(self, *args, **kwargs):
            shared.stopping.set()
            return super()._generate(*args, **kwargs)

    decide = script(("decide_claim", DECLINE))
    helper = Interrupted(messages=decide.messages)
    plan = ("write_todos", {"todos": [{"text": "CLM-1001", "status": "to_do"}]})
    leader = script(plan, ("work_claim", {"claim_id": "CLM-1001"}))
    models(*([helper] if "CLM-1001" in args else [leader, helper]))
    assert command(args) == 1
    assert "It was stopped by hand." in capsys.readouterr().out
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting"
    assert len(claim["failures"]) == 1
    run = client.get("/api/runs/current").json()
    assert run is None or run["finished_at"]
