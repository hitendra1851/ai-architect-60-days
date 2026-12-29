"""Scripted models that stand in for a real one."""

from itertools import chain, count

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from pydantic import Field

APPROVE = {
    "decision": "approve",
    "payout": 420,
    "reason": "The delay is covered.",
    "policy_section": "Policy wording, 3. Trip Delay",
}
DECLINE = APPROVE | {"decision": "decline", "payout": 0}


class StubModel(GenericFakeChatModel):
    """Gives scripted replies in order, and raises any that are errors."""

    seen: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        reply = next(self.messages)
        if isinstance(reply, Exception):
            raise reply
        self.messages = chain([reply], self.messages)
        return super()._generate(messages, *args, **kwargs)


def script(*replies, final="Finished."):
    """Script a model from (tool, arguments) pairs and errors, then a last message.

    The last message is repeated for as long as the agent is sent back.
    """
    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": reply[0], "args": reply[1], "id": str(i)}],
        )
        if isinstance(reply, tuple)
        else reply
        for i, reply in enumerate(replies)
    ]
    last = (AIMessage(content=final) for _ in count())
    return StubModel(messages=chain(messages, last))


def broken_call(name):
    """Return a reply whose tool call is not valid JSON."""
    call = {"name": name, "args": '{"decision": "decl', "id": "broken", "error": None}
    return AIMessage(content="", invalid_tool_calls=[call])


class ProviderError(Exception):
    """A model call that the provider answered with an error status."""

    def __init__(self, status_code):
        super().__init__(f"Status {status_code}")
        self.status_code = status_code
