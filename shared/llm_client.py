"""Shared Claude client for the 60-day exercises.

Usage:
    from shared.llm_client import ask
    print(ask("Say hi"))

    from shared.llm_client import client, MODEL   # for raw SDK calls (streaming etc.)
"""

import os
from dataclasses import dataclass
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL = os.getenv("MODEL", "claude-sonnet-5-5")

# One client for the whole process; reads ANTHROPIC_API_KEY from the environment.
client = Anthropic()


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int
    output_tokens: int

    def __str__(self) -> str:
        return (
            f"{self.text}\n"
            f"[{self.model} | input: {self.input_tokens} tokens, "
            f"output: {self.output_tokens} tokens]"
        )


def ask(
    prompt: str,
    system: str | None = None,
    model: str | None = None,
    max_tokens: int = 1024,
) -> LLMResponse:
    """Send one user message to Claude and return the reply with token usage."""
    kwargs = {
        "model": model or MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system

    response = client.messages.create(**kwargs)
    text = "".join(block.text for block in response.content if block.type == "text")
    return LLMResponse(
        text=text,
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
