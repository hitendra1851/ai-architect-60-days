"""The real model client, against a provider on this computer that answers errors."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from agent import shared


@pytest.fixture
def provider(monkeypatch):
    """Start a provider that answers every call with one status."""

    class Handler(BaseHTTPRequestHandler):
        status = 200

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"error": {"message": "No", "code": self.status}})
            self.send_response(self.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setattr(shared, "OPENROUTER_BASE_URL", url)
    yield Handler
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("status", "account", "retry", "sentence"),
    [
        (401, True, False, "OpenRouter refused the API key."),
        (402, True, False, "The OpenRouter account has no credit."),
        (404, True, False, "OpenRouter does not have this model."),
        (429, False, True, "The model provider is unavailable."),
        (503, False, True, "The model provider is unavailable."),
    ],
)
def test_real_provider_errors(provider, status, account, retry, sentence):
    provider.status = status
    with pytest.raises(Exception, match="No") as caught:
        shared.model().invoke("Hello")
    assert shared.account_problem(caught.value) is account
    assert shared.can_retry(caught.value) is retry
    assert shared.explain(caught.value) == sentence


def test_the_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert shared.model().model_name == "deepseek/deepseek-v4.1-flash"
    assert shared.model().reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert shared.model().model_name == "openrouter/free"
    assert shared.model().reasoning_effort is None
    monkeypatch.setenv("MODEL_NAME", shared.DEFAULT_MODEL)
    assert shared.model().reasoning_effort == "low"
