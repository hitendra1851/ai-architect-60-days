"""What both agents use: the backend, the model and retries."""

import logging
import os
import time
from collections.abc import Callable
from threading import Event
from typing import Any

import httpx
from dotenv import load_dotenv
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRetryMiddleware,
    after_model,
)
from langchain_core.exceptions import ModelError
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
MODEL_TIMEOUT = 120
MODEL_RETRIES = 4
MAX_REPLY_TOKENS = 4000
MAX_REMINDERS = 3
BACKEND_WAITS = (1, 2, 4)
# A bad key, no credit and a model that doesn't exist.
ACCOUNT_ERRORS = {
    401: "OpenRouter refused the API key.",
    402: "The OpenRouter account has no credit.",
    404: "OpenRouter does not have this model.",
}

logger = logging.getLogger(__name__)

# Set when someone asks the agent to stop.
stopping = Event()


class StoppedError(Exception):
    """The agent was asked to stop."""


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    url = os.getenv("BACKEND_URL") or "http://127.0.0.1:8000"
    return httpx.Client(
        base_url=url, timeout=30, transport=httpx.HTTPTransport(retries=3)
    )


def persist[T](action: Callable[[], T]) -> T:
    """Do something that is safe to repeat, again after a wait if the backend fails."""
    for wait in BACKEND_WAITS:
        try:
            return action()
        except httpx.HTTPError:
            time.sleep(wait)
    return action()


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default."""
    name = os.getenv("MODEL_NAME") or DEFAULT_MODEL
    return ChatOpenAI(
        model=name,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort="low" if name == DEFAULT_MODEL else None,
        max_completion_tokens=MAX_REPLY_TOKENS,
        timeout=MODEL_TIMEOUT,
        max_retries=0,
    )


def account_problem(error: Exception) -> bool:
    """Say whether the account or the model name is at fault, so no claim can work."""
    return getattr(error, "status_code", None) in ACCOUNT_ERRORS


def explain(error: Exception) -> str:
    """Say in one sentence what went wrong, for people who don't read code."""
    status = getattr(error, "status_code", None)
    match error:
        case StoppedError():
            return "It was stopped by hand."
        case httpx.ConnectError():
            return "The backend is not running. Start it with npm run dev."
        case httpx.HTTPError():
            return "The backend did not answer properly."
        case _ if status in ACCOUNT_ERRORS:
            return ACCOUNT_ERRORS[status]
        case _ if can_retry(error) and (status or isinstance(error, ModelError)):
            return "The model provider is unavailable."
        case _:
            logger.warning("Unexpected error", exc_info=error)
            return f"Something went wrong ({type(error).__name__})."


def can_retry(error: Exception) -> bool:
    """Say whether a failed model call is worth making again."""
    if isinstance(error, ModelError):
        return error.is_retryable
    return not account_problem(error)


def model_retries() -> AgentMiddleware[Any, Any, Any]:
    """Return the middleware that makes a failed model call again after a wait."""
    return ModelRetryMiddleware(
        max_retries=MODEL_RETRIES, retry_on=can_retry, on_failure="error"
    )


def finishing_check(check: Callable[[str], str]) -> AgentMiddleware[Any, Any, Any]:
    """Return the middleware that sends an agent back when it finishes too soon.

    The check is given the agent's last message and says what is unfinished.
    """
    reminders = 0

    @after_model(can_jump_to=["model"])
    def finish_only_when_done(state: Any, runtime: Any) -> dict[str, Any] | None:
        nonlocal reminders
        if stopping.is_set():
            raise StoppedError
        last = state["messages"][-1]
        # Every tool call needs an answer, or the provider refuses the next request.
        broken: list[Any] = [
            ToolMessage("This call was not valid JSON. Send it again.", tool_call_id=i)
            for i in (call["id"] for call in last.invalid_tool_calls)
        ]
        if last.tool_calls:
            return {"messages": broken}
        if reminders == MAX_REMINDERS or not (problems := check(last.text)):
            return None
        reminders += 1
        reminder = HumanMessage(f"You are not finished. {problems}")
        return {"messages": [*broken, reminder], "jump_to": "model"}

    return finish_only_when_done


def outcome(response: httpx.Response) -> dict[str, Any] | str:
    """Return the backend's answer, or why it refused, for the model to act on."""
    if response.is_client_error:
        return f"Refused: {response.json()['detail']}"
    return response.raise_for_status().json()
