import time

import pytest
from fastapi.testclient import TestClient

from agent import shared
from backend.main import app


@pytest.fixture(autouse=True)
def client(tmp_path, monkeypatch):
    shared.stopping.clear()
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(shared, "backend", lambda: TestClient(app))
    monkeypatch.setattr(time, "sleep", lambda _: None)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def models(monkeypatch):
    """Give each new agent the next of these models."""

    def use(*stubs):
        queue = iter(stubs)
        monkeypatch.setattr(shared, "model", lambda: next(queue))

    return use
