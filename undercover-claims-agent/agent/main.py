"""The UnderCover Agent."""

import os
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
MAX_GRAPH_STEPS = 40
LONGEST_RESULT = 300
MAX_REPLY_TOKENS = 4000
MAX_RETRIES = 10


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    url = os.getenv("BACKEND_URL") or "http://127.0.0.1:8000"
    return httpx.Client(base_url=url, timeout=30)


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        max_completion_tokens=MAX_REPLY_TOKENS,
        max_retries=MAX_RETRIES,
    )


def claim_tools(client: httpx.Client, claim_id: str) -> list[BaseTool]:
    """Return the agent's tools, which work on this one claim."""
    url = f"/api/claims/{claim_id}"

    @tool
    def read_claim() -> str:
        """Read the claim, the customer's policy and their claim history."""
        return client.get(url).raise_for_status().text

    @tool
    def read_policy_wording() -> str:
        """Read the full policy wording."""
        return client.get("/api/policy-wording").raise_for_status().json()["text"]

    @tool
    def decide_claim(
        decision: Literal["approve", "decline", "refer"],
        payout: float,
        reason: str,
        policy_section: str,
    ) -> str:
        """Record the decision on the claim.

        Args:
            decision: Approve, decline or refer.
            payout: The payout in US dollars, or 0 for a decline or a referral.
            reason: The explanation, in two or three sentences.
            policy_section: The section of the wording the decision relies on.
        """
        response = client.post(
            f"{url}/decision",
            json={
                "decision": decision,
                "payout": payout,
                "reason": reason,
                "policy_section": policy_section,
            },
        )
        return outcome(response)

    @tool
    def pay_claim(amount: float) -> str:
        """Pay the approved payout, in US dollars."""
        return outcome(client.post(f"{url}/payment", json={"amount": amount}))

    return [read_claim, read_policy_wording, decide_claim, pay_claim]


def outcome(response: httpx.Response) -> str:
    """Tell the model what happened, including why the backend refused."""
    if response.is_client_error:
        return f"Refused: {response.json()['detail']}"
    status = response.raise_for_status().json()["status"]
    return {
        "in_progress": "Approved. Now pay the claim.",
        "waiting_for_signoff": "Approved. The payment waits for a handler's sign-off.",
        "decided": "Done. The claim is decided.",
    }[status]


def describe_call(name: str, args: dict[str, Any]) -> str:
    """Say what a tool call does, for the handlers who are watching."""
    match name:
        case "read_claim":
            return "Read the claim, the policy and the claim history"
        case "read_policy_wording":
            return "Read the policy wording"
        case "decide_claim":
            return f"Decide the claim: {args['decision']}, ${args['payout']:,.2f}"
        case "pay_claim":
            return f"Pay ${args['amount']:,.2f}"
        case _:
            return f"Call {name}"


def steps(message: AnyMessage) -> list[dict[str, str]]:
    """Turn one message of the run into the steps to record."""
    text = message.text
    if isinstance(message, ToolMessage):
        if len(text) > LONGEST_RESULT:
            text = f"Received {len(text):,} characters"
        return [{"kind": "tool_result", "text": text}]
    found = [{"kind": "message", "text": text}] if text else []
    if isinstance(message, AIMessage):
        found += [
            {"kind": "tool_call", "text": describe_call(call["name"], call["args"])}
            for call in message.tool_calls
        ]
    return found


def run(
    claim_id: str, thread_id: str, llm: BaseChatModel | None = None
) -> dict[str, Any]:
    """Work one claim, recording each step, and return the claim as it stands."""
    with backend() as client:
        url = f"/api/claims/{claim_id}"
        client.post(f"{url}/start", json={"thread_id": thread_id}).raise_for_status()
        agent = create_agent(
            llm or model(),
            tools=claim_tools(client, claim_id),
            system_prompt=client.get("/api/instructions")
            .raise_for_status()
            .json()["text"],
        )
        updates = agent.stream(
            {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
            config={
                "configurable": {"thread_id": thread_id},
                "recursion_limit": MAX_GRAPH_STEPS,
            },
            stream_mode="updates",
        )
        for update in updates:
            for node in update.values():
                for message in node["messages"]:
                    for step in steps(message):
                        client.post(f"{url}/steps", json=step).raise_for_status()
        return client.get(url).raise_for_status().json()
